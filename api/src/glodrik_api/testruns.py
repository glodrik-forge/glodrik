# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Personal API tokens and test runs of a working copy, for the glodrik CLI.

Personal API tokens act as their user (with the user's permissions, while the user is enabled) until they expire
or are revoked; only their SHA-256 hash is stored. The CLI signs in with one.

A test run runs a working copy from a developer's machine on a worker, with an inventory's hosts, credentials and
gateways, without a template and without committing: what a template would hold comes with the run and is kept
on the job (run_settings; nothing to clean up afterwards). It needs the "test" capability on the team the job
goes in (the Tester or Admin role) and use on the inventory (and the credential, if one is named).

1. POST /api/test-runs: the job, "waiting" for its upload, with the upload's SHA-256 and size.
2. PUT /api/test-runs/{id}/upload: the working copy (tar.gz), checked (size, hash, a tarball of plain files and
   directories with relative paths), stored in job_uploads; the job is pending and dispatched. A copy that isn't
   one ends the run with the reason.
3. The worker gets it from GET /api/internal/jobs/{id}/upload and runs it like a local project. The upload is
   deleted when the job ends (lifecycle.finish); its hash, size and file count stay on the job and in the
   audit log. A run whose upload never comes ends after UPLOAD_WAIT.

Test runs are jobs of kind "playbook" with trigger "cli", labelled External: no template, no notifications, not
in the Overview's figures; they can be canceled (by whoever started them, or with test on the team), not
launched again.
"""

from __future__ import annotations

import hashlib
import io
import os
import posixpath
import tarfile
import uuid
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from . import audit, auth, jobspec, lifecycle
from . import models as m
from . import schemas as s
from .access import TEST, USE
from .app import AccessDep, CurrentSession, SessionDep, SignedIn, Worker


def max_upload(request: Request) -> int:
    """The largest working copy a test run may upload, compressed (the settings page, GLODRIK_TEST_RUN_MAX_MB);
    it may unpack to 4 times that."""
    return int(request.app.state.settings.test_run_max_mb * 1024 * 1024)


MAX_FILES = 20_000
UPLOAD_WAIT = timedelta(minutes=10)

router = APIRouter(prefix="/api")
user = APIRouter(dependencies=[SignedIn])
internal = APIRouter(prefix="/internal", dependencies=[Worker])


# --- personal API tokens ------------------------------------------------------------------------------------


@user.get("/me/tokens", response_model=list[s.ApiTokenOut])
def list_tokens(found: CurrentSession, session: SessionDep):
    return session.scalars(
        select(m.ApiToken).where(m.ApiToken.user_id == found.user.id).order_by(m.ApiToken.created_at.desc())
    ).all()


@user.post("/me/tokens", response_model=s.ApiTokenCreated, status_code=201)
def create_token(body: s.ApiTokenIn, found: CurrentSession, session: SessionDep):
    """A new token with the user's permissions; its value is in this answer only."""
    from .routes import commit

    value = auth.new_api_token()
    expires = datetime.now(UTC) + timedelta(days=body.expires_days) if body.expires_days else None
    t = m.ApiToken(
        id=uuid.uuid4(), user_id=found.user.id, name=body.name, token_hash=auth.token_hash(value), expires_at=expires
    )
    session.add(t)
    audit.record(
        session,
        "api_token.created",
        "user",
        found.user.id,
        found.user.username,
        {"token": body.name, "expires_at": expires},
    )
    commit(session, unique="a token of that name exists already")
    return s.ApiTokenCreated.model_validate({**s.ApiTokenOut.model_validate(t).model_dump(), "token": value})


@user.delete("/me/tokens/{id}", status_code=204)
def delete_token(id: uuid.UUID, found: CurrentSession, session: SessionDep) -> Response:
    t = session.get(m.ApiToken, id)
    if t is None or t.user_id != found.user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "token not found")
    session.delete(t)
    audit.record(session, "api_token.revoked", "user", found.user.id, found.user.username, {"token": t.name})
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- test runs ------------------------------------------------------------------------------------------------


@user.post("/test-runs", response_model=s.JobOut, status_code=201)
def create_test_run(body: s.TestRunIn, request: Request, found: CurrentSession, session: SessionDep, acc: AccessDep):
    """A test run waiting for its upload. Needs test on the team (the inventory's unless team_id names another of
    the organization), use on the inventory, the execution environment and the credentials."""
    from .routes import _owned, use_ref, vault_credentials

    inv = _owned(session, acc, "inventory", body.inventory_id, USE)
    team_id = body.team_id or inv.team_id
    if team_id is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "team_id: the inventory belongs to the organization; name the team the run goes in",
        )
    team = session.get(m.Team, team_id)
    if team is None or team.organization_id != inv.organization_id or not acc.sees_team(team_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "team not found")
    if TEST not in acc.team(team_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "not allowed: test runs need the Tester role on the team")
    cred = None
    if body.credential_id is not None:
        cred = _owned(session, acc, "credential", body.credential_id, USE)
        if cred.kind != "ssh" or cred.organization_id != inv.organization_id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "credential_id: a machine credential of the inventory's organization",
            )
    default = cred or team.default_credential or team.organization.default_credential
    if asking := jobspec.asking_credentials(session, inv.id, default):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "machine credentials ask for secrets at launch, which a test run can't enter: "
            + ", ".join(c.name for c in asking),
        )
    vaults = vault_credentials(session, acc, body.vault_credential_ids, inv.organization_id)
    ee = use_ref(
        session,
        acc,
        "execution_environment",
        body.execution_environment_id,
        "execution_environment_id",
        inv.organization_id,
    )
    playbook = PurePosixPath(body.playbook)
    if playbook.is_absolute() or ".." in playbook.parts:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "playbook: a relative path in the working copy")
    if body.upload.size > (limit := max_upload(request)):
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"the working copy is larger than {limit // 1024 // 1024} MB (Settings, test runs)",
        )
    external = {k: v for k, v in body.external.items() if k in ("controller", "user", "cwd", "git", "cli_version")}
    external["upload"] = body.upload.model_dump()
    external["install_requirements"] = body.install_requirements
    external |= {k: v for k in ("roles_path", "collections_path") if (v := getattr(body, k))}
    job = m.Job(
        id=uuid.uuid4(),
        kind="playbook",
        trigger="cli",
        status="waiting",
        pending_reason="waiting for the working copy from the CLI",
        template_name=playbook.name[:127],
        playbook=str(playbook),
        inventory_id=inv.id,
        organization_id=team.organization_id,
        team_id=team.id,
        ee_image=ee.image,
        execution_environment_id=ee.id,
        limit=body.limit,
        extra_vars=body.extra_vars,
        timeout_seconds=body.timeout_seconds,
        strict_scope=body.strict_scope,
        launched_by_id=found.user.id,
        launched_by=found.user.username,
        external=external,
        run_settings={
            "credential_id": str(body.credential_id) if body.credential_id else None,
            "vault_credential_ids": [str(c.id) for c in vaults],
            "delegate_hosts": list(body.delegate_hosts),
        },
    )
    session.add(job)
    session.commit()
    return job


def check_tarball(data: bytes, max_unpacked: int) -> int:
    """The number of files, if data is a tar.gz of plain files and directories with relative paths inside it,
    not unpacking to more than max_unpacked bytes; else 422 saying why."""

    def bad(why: str) -> HTTPException:
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"the working copy {why}")

    files = total = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            for member in tar:
                path = PurePosixPath(member.name)
                if path.is_absolute() or ".." in path.parts:
                    raise bad(f"has a path outside it: {member.name!r}")
                if member.issym() or member.islnk():
                    # A symlink's target starts at its directory, a hard link's at the copy's.
                    target = posixpath.normpath(path.parent / member.linkname if member.issym() else member.linkname)
                    if PurePosixPath(target).is_absolute() or PurePosixPath(target).parts[:1] == ("..",):
                        raise bad(f"has a link pointing outside it: {member.name!r}")
                elif not (member.isfile() or member.isdir()):
                    raise bad(f"has something that isn't a file or directory: {member.name!r}")
                files += member.isfile()
                total += member.size
                if total > max_unpacked or files > MAX_FILES:
                    raise bad(f"unpacks to more than {max_unpacked // 1024 // 1024} MB or {MAX_FILES} files")
    except (tarfile.TarError, OSError, EOFError) as e:
        raise bad(f"isn't a tar.gz archive ({e})") from None
    return files


def _store_upload(request: Request, id: uuid.UUID, data: bytes, user_id: uuid.UUID, session) -> m.Job:
    from .routes import dispatch_now

    job = session.scalars(select(m.Job).where(m.Job.id == id).with_for_update()).first()
    if job is None or job.trigger != "cli" or job.launched_by_id != user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "test run not found")
    if job.status != "waiting" or session.get(m.JobUpload, id) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"the test run is {job.status}, not waiting for its upload")
    want = (job.external or {}).get("upload") or {}
    if len(data) != want.get("size") or hashlib.sha256(data).hexdigest() != want.get("sha256"):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "the working copy isn't the one announced (size or SHA-256 differ)"
        )
    try:
        files = check_tarball(data, 4 * max_upload(request))
    except HTTPException as e:  # the announced copy, which can't get better: the run ends
        done = lifecycle.finish(session, job, "error", error=str(e.detail))
        session.commit()
        lifecycle.publish(request.app.state.valkey, request.app.state.keys, done)
        raise
    session.add(m.JobUpload(job_id=job.id, data=data))
    job.external = {**job.external, "upload": {**want, "files": files}}
    job.status, job.pending_reason = "pending", None
    x = job.external
    audit.record(
        session,
        "job.test_run",
        "job",
        job.id,
        f"#{job.number} {job.template_name}",
        {
            "job": job.number,
            "playbook": job.playbook,
            "inventory_id": job.inventory_id,
            "limit": job.limit,
            "extra_vars": job.extra_vars or None,
            "sha256": want.get("sha256"),
            "size": len(data),
            "files": files,
            "controller": x.get("controller"),
            "cwd": x.get("cwd"),
            "commit": (x.get("git") or {}).get("commit"),
            "install_requirements": x.get("install_requirements"),
        },
        organization_id=job.organization_id,
        team_id=job.team_id,
    )
    session.commit()
    dispatch_now(request.app.state, session, job)
    return job


@user.put("/test-runs/{id}/upload", response_model=s.JobOut)
async def upload(id: uuid.UUID, request: Request, found: CurrentSession, session: SessionDep):
    """The working copy as tar.gz (the request's body); by whoever created the run."""
    limit = max_upload(request)
    if int(request.headers.get("content-length") or 0) > limit:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "the working copy is too large")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "the working copy is too large")
    return await run_in_threadpool(_store_upload, request, id, bytes(data), found.user.id, session)


@internal.get("/jobs/{id}/upload")
def worker_upload(id: uuid.UUID, session: SessionDep) -> Response:
    """A test run's working copy, for the worker running it."""
    up = session.get(m.JobUpload, id)
    if up is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no working copy (the job has ended?)")
    return Response(up.data, media_type="application/gzip")


# --- the CLI ------------------------------------------------------------------------------------------------

CLI_DIR = Path(__file__).resolve().parents[3] / "cli" / "src"


def cli_dir() -> Path:
    return Path(os.environ.get("GLODRIK_CLI_DIR") or CLI_DIR)


def build_cli(root: Path) -> bytes:
    """The CLI as a Python zip application: python3 glodrik.pyz, or chmod +x and run it."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted((root / "glodrik_cli").rglob("*.py")):
            z.write(p, p.relative_to(root).as_posix())
        z.writestr("__main__.py", "from glodrik_cli.main import main\nraise SystemExit(main())\n")
    return b"#!/usr/bin/env python3\n" + buf.getvalue()


@router.get("/cli/glodrik.pyz")
def cli() -> Response:
    """The glodrik CLI as a single file (Python 3.12 or later, nothing else). No authentication."""
    root = cli_dir()
    if not (root / "glodrik_cli").is_dir():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "the CLI isn't installed with this backend (GLODRIK_CLI_DIR)")
    return Response(
        build_cli(root),
        media_type="application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="glodrik.pyz"'},
    )


router.include_router(user)
router.include_router(internal)
