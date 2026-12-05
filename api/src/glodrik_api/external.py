# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""External runs: Ansible runs on other machines (customers' own controllers), reported by the glodrik.report
collection's callback plugin (docs: design/external-runs.md).

A team's reporting token may only do this: create a run (a job of kind "external" in the token's team, running),
send its events in batches (ansible-runner's shape, as the worker's; stored by events.py from the same stream)
and finish it. A run that stops reporting for STALE is ended by the reaper (lifecycle.reap). Runs can't be
canceled or launched again from Glodrik: they run elsewhere.

Tokens are created by the team's admins (organization admins included) and shown once; only their SHA-256
hash is stored. The collection itself is served as a tarball (GET /api/external/collection), built from the
collection's directory (GLODRIK_COLLECTION_DIR: in the image, the version api/Containerfile pins from its own
repository): ansible-galaxy collection install <GLODRIK_URL>/api/external/collection.
"""

from __future__ import annotations

import fnmatch
import hashlib
import io
import json
import os
import re
import secrets
import tarfile
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import audit, auth
from . import models as m
from . import schemas as s
from .access import ADMIN
from .app import AccessDep, CurrentSession, SessionDep, SignedIn, get_session

TOKEN_PREFIX = "glodrik_rt_"  # noqa: S105
STALE = timedelta(minutes=10)  # without a report (the plugin sends one a minute while it runs)
MAX_EVENTS = 500_000  # per run
MAX_EVENT_BYTES = 1_000_000  # one event, as JSON; bigger ones are cut
EVENT_PREFIXES = ("playbook_on_", "runner_", "verbose", "debug", "warning", "error", "deprecated")
USED_EVERY = timedelta(minutes=1)  # last_used_at is written at most this often

router = APIRouter(prefix="/api")
manage = APIRouter(dependencies=[SignedIn])


# --- the reporting token -------------------------------------------------------------------------------


def new_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def reporter(
    session: Annotated[Session, Depends(get_session)], authorization: Annotated[str | None, Header()] = None
) -> m.ReportToken:
    """The reporting token of the request: 401 for anything else (a user's session isn't one)."""
    token = authorization.removeprefix("Bearer ") if authorization and authorization.startswith("Bearer ") else ""
    found = (
        session.scalar(select(m.ReportToken).where(m.ReportToken.token_hash == auth.token_hash(token)))
        if token.startswith(TOKEN_PREFIX)
        else None
    )
    if found is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "invalid reporting token", headers={"WWW-Authenticate": "Bearer"}
        )
    now = datetime.now(UTC)
    if found.last_used_at is None or found.last_used_at < now - USED_EVERY:
        found.last_used_at = now
    session.info["actor"] = audit.system(f"reporting token {found.name}")
    return found


Reporter = Annotated[m.ReportToken, Depends(reporter)]


def _run(session, token: m.ReportToken, id: uuid.UUID) -> m.Job:
    """A run of this token, locked; 404 for other jobs (they aren't the token's business)."""
    job = session.scalars(select(m.Job).where(m.Job.id == id).with_for_update()).first()
    if job is None or job.kind != "external" or job.report_token_id != token.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "run not found")
    return job


# --- reporting ---------------------------------------------------------------------------------------------


@router.post("/external/runs", response_model=s.ExternalRunOut, status_code=201)
def start_run(body: s.ExternalRunIn, session: SessionDep, token: Reporter, request: Request):
    """A playbook started on a controller: a running job in the token's team."""
    info = body.model_dump(exclude={"playbook", "limit"}, exclude_none=True)
    info["token"] = token.name
    now = datetime.now(UTC)
    who = f"{body.user}@{body.controller}" if body.user else body.controller
    job = m.Job(
        id=uuid.uuid4(),
        kind="external",
        trigger="external",
        status="running",
        organization_id=token.organization_id,
        team_id=token.team_id,
        template_name=os.path.basename(body.playbook)[:127] or body.playbook[:127],
        playbook=body.playbook,
        limit=body.limit,
        launched_by=who[:63],
        extra_vars={},
        external=info,
        report_token_id=token.id,
        started_at=now,
        reported_at=now,
    )
    session.add(job)
    session.commit()
    base = request.app.state.settings.public_url
    return s.ExternalRunOut(id=job.id, number=job.number, url=f"{base}/jobs/{job.id}" if base else None)


def _clean(ev: dict) -> dict | None:
    """An event as the store expects it, with what its columns hold cut to size; None if it isn't one."""
    try:
        counter = int(ev["counter"])
    except KeyError, TypeError, ValueError:
        return None
    name = ev.get("event")
    if not isinstance(name, str) or not name.startswith(EVENT_PREFIXES) or not 0 < counter < 2**31:
        return None
    data = ev.get("event_data")
    data = data if isinstance(data, dict) else {}
    if not isinstance(data.get("host"), (str, type(None))):
        data["host"] = str(data["host"])
    if data.get("host"):
        data["host"] = data["host"][:253]
    for k in ("task_uuid", "resolved_action", "task_action"):
        if k in data and data[k] is not None:
            data[k] = str(data[k])[:255]
    out = {
        **ev,
        "counter": counter,
        "event": name[:63],
        "event_data": data,
        "stdout": ev["stdout"] if isinstance(ev.get("stdout"), str) else "",
    }
    raw = json.dumps(out, default=str)
    if len(raw) > MAX_EVENT_BYTES:  # the result goes first; the line that says what happened stays
        data.pop("res", None)
        out["stdout"] = out["stdout"][:10_000]
        data["glodrik_truncated"] = True
        raw = json.dumps(out, default=str)
    return json.loads(raw)


@router.post("/external/runs/{id}/events", status_code=202)
def run_events(id: uuid.UUID, body: s.ExternalEventsIn, session: SessionDep, token: Reporter, request: Request):
    """A batch of the run's events (stored in the background, as a worker's); an empty batch says it's alive.
    Sending a batch again is harmless: events are stored once per counter."""
    job = _run(session, token, id)
    if job.status != "running":
        raise HTTPException(status.HTTP_409_CONFLICT, f"the run is {job.status}")
    events = [e for e in (_clean(x) for x in body.events) if e is not None]
    if events and max(e["counter"] for e in events) > MAX_EVENTS:
        raise HTTPException(status.HTTP_409_CONFLICT, f"a run has at most {MAX_EVENTS} events")
    v, keys = request.app.state.valkey, request.app.state.keys
    if events:
        pipe = v.pipeline(transaction=False)
        for e in events:
            pipe.xadd(keys.events, {"job_id": str(job.id), "event": json.dumps(e)}, maxlen=1_000_000, approximate=True)
        pipe.execute()
    job.reported_at = datetime.now(UTC)
    session.commit()
    return {"accepted": len(events), "refused": len(body.events) - len(events)}


@router.post("/external/runs/{id}/finish", response_model=s.ExternalRunOut)
def finish_run(id: uuid.UUID, body: s.ExternalFinishIn, session: SessionDep, token: Reporter, request: Request):
    """The playbook ended: its result (from the play recap), and how many events were sent."""
    from . import lifecycle

    job = _run(session, token, id)
    if job.status != "running":
        raise HTTPException(status.HTTP_409_CONFLICT, f"the run is already {job.status}")
    job.reported_at = datetime.now(UTC)
    lifecycle.finish(session, job, body.status, rc=body.rc, event_count=body.event_count, error=body.error)
    session.commit()
    base = request.app.state.settings.public_url
    return s.ExternalRunOut(id=job.id, number=job.number, url=f"{base}/jobs/{job.id}" if base else None)


def stale_error(job: m.Job) -> str:
    where = (job.external or {}).get("controller") or "the controller"
    return (
        f"stopped reporting: no word from {where} for {int(STALE.total_seconds() // 60)} minutes "
        "(ansible-playbook was killed, or lost its connection to Glodrik)"
    )


# --- tokens --------------------------------------------------------------------------------------------------


def _team(session, acc, team_id: uuid.UUID) -> m.Team:
    team = session.get(m.Team, team_id)
    if team is None or not acc.sees_team(team_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "team not found")
    if ADMIN not in acc.team(team_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "not allowed: needs admin on the team")
    return team


@manage.get("/report-tokens", response_model=list[s.ReportTokenOut])
def list_tokens(session: SessionDep, acc: AccessDep, organization: uuid.UUID | None = None):
    """The reporting tokens of the teams the user is an admin of."""
    stmt = select(m.ReportToken).order_by(m.ReportToken.name)
    if organization is not None:
        stmt = stmt.where(m.ReportToken.organization_id == organization)
    return [t for t in session.scalars(stmt) if ADMIN in acc.team(t.team_id)]


@manage.post("/report-tokens", response_model=s.ReportTokenCreated, status_code=201)
def create_token(body: s.ReportTokenIn, session: SessionDep, acc: AccessDep, found: CurrentSession):
    """A new token for the team; its value is in this answer only."""
    from .routes import commit

    team = _team(session, acc, body.team_id)
    value = new_token()
    t = m.ReportToken(
        id=uuid.uuid4(),
        organization_id=team.organization_id,
        team_id=team.id,
        name=body.name,
        token_hash=auth.token_hash(value),
        created_by=found.user.username,
    )
    session.add(t)
    commit(session)
    return s.ReportTokenCreated.model_validate({**s.ReportTokenOut.model_validate(t).model_dump(), "token": value})


@manage.delete("/report-tokens/{id}", status_code=204)
def delete_token(id: uuid.UUID, session: SessionDep, acc: AccessDep) -> Response:
    """Revokes it at once; its runs stay (a running one ends as stale)."""
    t = session.get(m.ReportToken, id)
    if t is None or ADMIN not in acc.team(t.team_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "token not found")
    session.delete(t)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


router.include_router(manage)


# --- the collection --------------------------------------------------------------------------------------------

SKIP = re.compile(r"(^|/)(__pycache__|\.pytest_cache|tests|\.git)(/|$)|\.pyc$|\.tar\.gz$")


def collection_dir() -> Path | None:
    """The collection's source (its own repository, ansible-collection-glodrik.report); without it, none is served."""
    found = os.environ.get("GLODRIK_COLLECTION_DIR")
    return Path(found) if found else None


def _ignored(rel: str, patterns: list[str]) -> bool:
    """galaxy.yml's build_ignore, as ansible-galaxy collection build reads it: a pattern (fnmatch) matches a file's
    or a directory's path; a directory's match leaves out all it holds."""
    parts = rel.split("/")
    return any(fnmatch.fnmatch("/".join(parts[:i]), pattern) for i in range(1, len(parts) + 1) for pattern in patterns)


def _galaxy_yml(path: Path) -> dict:
    """galaxy.yml's top-level scalars and lists (the subset the collection's file uses; no YAML library)."""
    out: dict = {}
    key = None
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith("  - ") and key:
            out.setdefault(key, []).append(line[4:].strip().strip("\"'"))
        elif ":" in line and not line.startswith(" "):
            key, value = (x.strip() for x in line.split(":", 1))
            out[key] = value.strip('"') if value else ([] if value == "" else value)
            if value in ("{}", "[]"):
                out[key] = {} if value == "{}" else []
    return out


def build_collection(root: Path) -> tuple[str, bytes]:
    """(file name, tarball) as ansible-galaxy collection build makes it: MANIFEST.json and FILES.json with
    every file's SHA-256, then the files."""
    info = _galaxy_yml(root / "galaxy.yml")
    ignore = info.get("build_ignore") or []
    files = sorted(
        p
        for p in root.rglob("*")
        if not SKIP.search(rel := p.relative_to(root).as_posix()) and rel != "galaxy.yml" and not _ignored(rel, ignore)
    )
    entries = [{"name": ".", "ftype": "dir", "chksum_type": None, "chksum_sha256": None, "format": 1}]
    for p in files:
        rel = p.relative_to(root).as_posix()
        if p.is_dir():
            entries.append({"name": rel, "ftype": "dir", "chksum_type": None, "chksum_sha256": None, "format": 1})
        else:
            entries.append(
                {
                    "name": rel,
                    "ftype": "file",
                    "chksum_type": "sha256",
                    "chksum_sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                    "format": 1,
                }
            )
    files_json = json.dumps({"files": entries, "format": 1}, indent=4).encode()
    keys = (
        "namespace",
        "name",
        "version",
        "authors",
        "readme",
        "tags",
        "description",
        "license",
        "license_file",
        "dependencies",
        "repository",
        "documentation",
        "homepage",
        "issues",
    )
    collection_info = {
        k: info.get(k, [] if k in ("authors", "tags", "license") else {} if k == "dependencies" else None) for k in keys
    }
    manifest = json.dumps(
        {
            "collection_info": collection_info,
            "file_manifest_file": {
                "name": "FILES.json",
                "ftype": "file",
                "chksum_type": "sha256",
                "chksum_sha256": hashlib.sha256(files_json).hexdigest(),
                "format": 1,
            },
            "format": 1,
        },
        indent=4,
    ).encode()
    buf = io.BytesIO()
    mtime = int(time.time())
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:

        def add(name: str, data: bytes | None, mode: int) -> None:
            ti = tarfile.TarInfo(name)
            ti.mtime, ti.mode, ti.uname = mtime, mode, ""
            if data is None:
                ti.type = tarfile.DIRTYPE
                tar.addfile(ti)
            else:
                ti.size = len(data)
                tar.addfile(ti, io.BytesIO(data))

        add("MANIFEST.json", manifest, 0o644)
        add("FILES.json", files_json, 0o644)
        for p in files:
            rel = p.relative_to(root).as_posix()
            add(rel, None if p.is_dir() else p.read_bytes(), 0o755 if p.is_dir() else 0o644)
    return f"{info['namespace']}-{info['name']}-{info['version']}.tar.gz", buf.getvalue()


@router.get("/external/collection")
def collection() -> Response:
    """The glodrik.report collection as a tarball, for ansible-galaxy collection install <this URL>. No
    authentication: it holds no secrets."""
    root = collection_dir()
    if root is None or not (root / "galaxy.yml").exists():
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "the collection isn't installed with this backend (GLODRIK_COLLECTION_DIR)"
        )
    name, data = build_collection(root)
    return Response(
        data, media_type="application/gzip", headers={"Content-Disposition": f'attachment; filename="{name}"'}
    )
