# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Library's Galaxy API (docs: design/library.md#installing): what ansible-galaxy (ansible-core 2.15 and later)
calls, at one URL per organization, /api/library/<organization>/ (its name, or its id):

    GET  /                                                  discovery: available_versions v1 (roles) and v3
    GET  v3/collections/[?namespace=]                       the collections one may see (for other Libraries' syncs)
    GET  v3/collections/<ns>/<name>/                        a collection
    GET  v3/collections/<ns>/<name>/versions/               its installable versions, in one page
    GET  v3/collections/<ns>/<name>/versions/<version>/     a version: download URL, SHA-256, dependencies
    GET  download/<ns>-<name>-<version>.tar.gz              the tarball, streamed from the storage
    POST v3/artifacts/collections/                          ansible-galaxy collection publish (multipart: file, sha256)
    GET  v3/imports/collections/<job id>/                   the publication's import, as Galaxy's import task
    GET  v1/roles/[?owner__username=&name=&page=&page_size=] roles, as ansible-galaxy role install looks them up
    GET  v1/roles/<id>/                                     a role
    GET  v1/roles/<id>/versions/                            its installable versions with their download URLs
    GET  v1/download/<signed>/<ns>.<role>-<version>.tar.gz  a role's tarball, without a token (see below)

The same under api/ (a server URL ending in /api/ works too). Errors come in Galaxy's v3 format.

ansible-galaxy uses the first server that has the v1 API for roles, and downloads a role's archive without
sending the token. So a version's download_url is signed (role_download_url): it names the version and an
expiry an hour away, with an HMAC of both by the secret key, and works without a token until then.

Tokens: ansible-galaxy sends "Authorization: Token <token>"; "Bearer" works too. A personal API token sees what its
user may see (view on a namespace installs from it, edit publishes there). A job's token (library_token, in the
Galaxy servers of a project sync's or test run's spec) is valid while the job is pending or running and sees what
the job's owner may use: the organization's namespaces, its team's and those shared with its team.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import mmap
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from . import audit, auth
from . import models as m
from .access import EDIT, VIEW, Access, owner_may_use
from .app import SessionDep
from .library_jobs import max_bytes, publish, store
from .library_store import CHUNK, SEMVER_RE, version_key

router = APIRouter(prefix="/api/library/{org}", include_in_schema=False)

JOB_TOKEN_PREFIX = "gldjob_"  # noqa: S105 - a prefix, not a secret
JOB_TOKEN_RE = re.compile(r"^gldjob_([0-9a-f]{32})_([0-9a-f]{64})$")
ROLE_DOWNLOAD_TTL = 3600  # seconds a role's signed download URL works
SIGNED_RE = re.compile(r"^([0-9a-f]{32})\.([0-9]{1,12})\.([0-9a-f]{64})$")


class GalaxyProblem(HTTPException):
    """An error in Galaxy's v3 format, which ansible-galaxy shows."""


def problem_response(_request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, HTTPException):
        raise exc
    codes = {401: "not_authenticated", 403: "permission_denied", 404: "not_found", 409: "conflict"}
    title = codes.get(exc.status_code, "invalid")
    return JSONResponse(
        {"errors": [{"status": str(exc.status_code), "code": title, "title": str(exc.detail), "detail": exc.detail}]},
        status_code=exc.status_code,
        headers=exc.headers,
    )


def library_url(public_url: str, org: m.Organization) -> str:
    return f"{public_url.rstrip('/')}/api/library/{quote(org.name, safe='')}/"


def library_token(secret_key: bytes, job_id: uuid.UUID) -> str:
    mac = hmac.new(secret_key, f"library:{job_id}".encode(), hashlib.sha256).hexdigest()
    return f"{JOB_TOKEN_PREFIX}{job_id.hex}_{mac}"


@dataclass
class Reader:
    """Who asks: a user (with their capabilities) or a job (with its owner's)."""

    user: m.User | None
    acc: Access | None
    job: m.Job | None

    def caps(self, ns: m.LibraryNamespace) -> frozenset[str]:
        if self.acc is not None:
            return self.acc.owned("namespace", ns)
        if self.job is None:
            return frozenset()
        if ns.organization_id == self.job.organization_id and owner_may_use(
            self.job.team_id, ns.team_id, set(ns.shared_team_ids)
        ):
            return frozenset({VIEW})
        return frozenset()

    def sees_org(self, org: m.Organization) -> bool:
        if self.acc is not None:
            return self.acc.sees_org(org.id)
        return self.job is not None and self.job.organization_id == org.id


def _job_reader(session: Session, secret_key: bytes, token: str) -> Reader | None:
    found = JOB_TOKEN_RE.match(token)
    if found is None:
        return None
    job_id = uuid.UUID(found[1])
    if not hmac.compare_digest(token, library_token(secret_key, job_id)):
        return None
    job = session.get(m.Job, job_id)
    if job is None or job.status not in ("pending", "running"):
        return None
    return Reader(None, None, job)


def reader(request: Request, session: SessionDep, authorization: Annotated[str | None, Header()] = None) -> Reader:
    token = None
    for scheme in ("Token ", "Bearer "):
        if authorization and authorization.startswith(scheme):
            token = authorization.removeprefix(scheme).strip()
    if not token:
        raise GalaxyProblem(
            status.HTTP_401_UNAUTHORIZED,
            "a token is needed: a personal API token of Glodrik (token in ansible.cfg)",
            headers={"WWW-Authenticate": "Token"},
        )
    found = auth.find_api_token(session, token) or auth.find_session(session, token)
    if found is not None:
        session.info["actor"] = audit.user(found.user)
        return Reader(found.user, Access(session, found.user), None)
    job = _job_reader(session, request.app.state.settings.secret_key, token)
    if job is not None:
        return job
    raise GalaxyProblem(status.HTTP_401_UNAUTHORIZED, "invalid or expired token", headers={"WWW-Authenticate": "Token"})


ReaderDep = Annotated[Reader, Depends(reader)]


def _org(session: Session, who: Reader, org: str) -> m.Organization:
    found = None
    try:
        found = session.get(m.Organization, uuid.UUID(org))
    except ValueError:
        pass
    if found is None:
        found = session.scalars(select(m.Organization).where(m.Organization.name == org)).first()
    if found is None or not who.sees_org(found):
        raise GalaxyProblem(status.HTTP_404_NOT_FOUND, "no such Library")
    return found


def _namespace(session: Session, who: Reader, org: m.Organization, name: str, cap: str = VIEW) -> m.LibraryNamespace:
    ns = session.scalars(
        select(m.LibraryNamespace).where(m.LibraryNamespace.organization_id == org.id, m.LibraryNamespace.name == name)
    ).first()
    caps = who.caps(ns) if ns is not None else frozenset()
    if ns is None or VIEW not in caps:
        raise GalaxyProblem(status.HTTP_404_NOT_FOUND, f"namespace {name} not found")
    if cap not in caps:
        raise GalaxyProblem(status.HTTP_403_FORBIDDEN, f"not allowed: needs edit on the namespace {name}")
    return ns


def _collection(session: Session, who: Reader, org: m.Organization, ns_name: str, name: str):
    ns = _namespace(session, who, org, ns_name)
    c = session.scalars(
        select(m.LibraryCollection).where(
            m.LibraryCollection.namespace_id == ns.id,
            m.LibraryCollection.kind == "collection",
            m.LibraryCollection.name == name,
        )
    ).first()
    if c is None or c.latest_version is None:
        raise GalaxyProblem(status.HTTP_404_NOT_FOUND, f"collection {ns_name}.{name} not found")
    return ns, c


def _versions(session: Session, c: m.LibraryCollection) -> list[m.LibraryCollectionVersion]:
    found = session.scalars(
        select(m.LibraryCollectionVersion).where(
            m.LibraryCollectionVersion.collection_id == c.id, m.LibraryCollectionVersion.state == "ok"
        )
    ).all()
    return sorted(found, key=lambda v: version_key(c.kind, v.version), reverse=True)


def _base(request: Request, org: str) -> str:
    """The path of the API root this request used: with or without api/."""
    prefix = f"/api/library/{quote(org, safe='')}/"
    return prefix + "api/" if request.url.path.startswith(f"/api/library/{org}/api/") else prefix


def _iso(t: datetime | None) -> str | None:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ") if t else None


def _collection_out(base: str, ns: m.LibraryNamespace, c: m.LibraryCollection) -> dict:
    href = f"{base}v3/collections/{ns.name}/{c.name}/"
    return {
        "href": href,
        "namespace": ns.name,
        "name": c.name,
        "deprecated": c.deprecated,
        "versions_url": f"{href}versions/",
        "highest_version": {"href": f"{href}versions/{c.latest_version}/", "version": c.latest_version},
        "created_at": _iso(c.created_at),
        "updated_at": _iso(c.updated_at),
    }


def discovery(org: str, session: SessionDep, who: ReaderDep):
    _org(session, who, org)
    return {
        "available_versions": {"v1": "v1/", "v3": "v3/"},
        "current_version": "v1",
        "description": "Glodrik Library",
    }


def list_collections(
    request: Request,
    org: str,
    session: SessionDep,
    who: ReaderDep,
    namespace: str | None = None,
    limit: int = 100,
    offset: int = 0,
):
    o = _org(session, who, org)
    base = _base(request, org)
    stmt = (
        select(m.LibraryCollection, m.LibraryNamespace)
        .join(m.LibraryNamespace, m.LibraryNamespace.id == m.LibraryCollection.namespace_id)
        .where(
            m.LibraryNamespace.organization_id == o.id,
            m.LibraryCollection.kind == "collection",
            m.LibraryCollection.latest_version.is_not(None),
        )
        .order_by(m.LibraryNamespace.name, m.LibraryCollection.name)
    )
    if namespace:
        stmt = stmt.where(m.LibraryNamespace.name == namespace)
    rows = [(c, ns) for c, ns in session.execute(stmt).all() if VIEW in who.caps(ns)]
    limit, offset = max(1, min(limit, 1000)), max(0, offset)
    page = rows[offset : offset + limit]
    more = offset + limit < len(rows)
    url = f"{base}v3/collections/"
    q = f"&namespace={quote(namespace)}" if namespace else ""
    return {
        "meta": {"count": len(rows)},
        "links": {
            "first": f"{url}?limit={limit}&offset=0{q}",
            "previous": f"{url}?limit={limit}&offset={max(0, offset - limit)}{q}" if offset else None,
            "next": f"{url}?limit={limit}&offset={offset + limit}{q}" if more else None,
            "last": f"{url}?limit={limit}&offset={max(0, (len(rows) - 1) // limit * limit)}{q}",
        },
        "data": [_collection_out(base, ns, c) for c, ns in page],
    }


def get_collection(request: Request, org: str, namespace: str, name: str, session: SessionDep, who: ReaderDep):
    o = _org(session, who, org)
    ns, c = _collection(session, who, o, namespace, name)
    return _collection_out(_base(request, org), ns, c)


def list_versions(request: Request, org: str, namespace: str, name: str, session: SessionDep, who: ReaderDep):
    """Every installable version, newest first, in one page."""
    o = _org(session, who, org)
    ns, c = _collection(session, who, o, namespace, name)
    base = _base(request, org)
    href = f"{base}v3/collections/{ns.name}/{c.name}/versions/"
    versions = _versions(session, c)
    return {
        "meta": {"count": len(versions)},
        "links": {"first": href, "previous": None, "next": None, "last": href},
        "data": [
            {
                "version": v.version,
                "href": f"{href}{v.version}/",
                "created_at": _iso(v.created_at),
                "updated_at": _iso(v.imported_at),
                "requires_ansible": v.requires_ansible,
                "marks": [],
            }
            for v in versions
        ],
    }


def get_version(
    request: Request, org: str, namespace: str, name: str, version: str, session: SessionDep, who: ReaderDep
):
    o = _org(session, who, org)
    ns, c = _collection(session, who, o, namespace, name)
    v = next((x for x in _versions(session, c) if x.version == version), None)
    if v is None:
        raise GalaxyProblem(status.HTTP_404_NOT_FOUND, f"{ns.name}.{c.name} {version} not found")
    base = _base(request, org)
    filename = f"{ns.name}-{c.name}-{v.version}.tar.gz"
    href = f"{base}v3/collections/{ns.name}/{c.name}/"
    info = v.manifest or {}
    return {
        "version": v.version,
        "href": f"{href}versions/{v.version}/",
        "download_url": f"/api/library/{quote(org, safe='')}/download/{filename}",
        "artifact": {"filename": filename, "sha256": v.sha256, "size": v.size},
        "namespace": {"name": ns.name},
        "collection": {"name": c.name, "href": href},
        "requires_ansible": v.requires_ansible,
        "metadata": {
            "dependencies": v.dependencies or {},
            **{
                k: info.get(k)
                for k in (
                    "authors",
                    "description",
                    "license",
                    "tags",
                    "repository",
                    "documentation",
                    "homepage",
                    "issues",
                )
            },
        },
        "signatures": [],
        "created_at": _iso(v.created_at),
        "updated_at": _iso(v.imported_at),
    }


FILENAME_RE = re.compile(r"^([a-z][a-z0-9_]{1,63})-([a-z][a-z0-9_]{1,63})-(.+)\.tar\.gz$")


def download(request: Request, org: str, filename: str, session: SessionDep, who: ReaderDep):
    found = FILENAME_RE.match(filename)
    if found is None or not SEMVER_RE.match(found[3]):
        raise GalaxyProblem(status.HTTP_404_NOT_FOUND, "not found")
    o = _org(session, who, org)
    ns, c = _collection(session, who, o, found[1], found[2])
    v = next((x for x in _versions(session, c) if x.version == found[3]), None)
    st = store(request.app.state.settings)
    if v is None or not st.exists(v.sha256):
        raise GalaxyProblem(status.HTTP_404_NOT_FOUND, "not found")
    return StreamingResponse(
        st.chunks(v.sha256),
        media_type="application/gzip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Content-Length": str(v.size)},
    )


async def receive(request: Request, limit: int) -> tuple[Path, str, int]:
    """The request's body into the Library's incoming directory; 413 past limit."""
    st = store(request.app.state.settings)
    if int(request.headers.get("content-length") or 0) > limit:
        raise GalaxyProblem(status.HTTP_413_CONTENT_TOO_LARGE, f"larger than {limit // 1024 // 1024} MB")
    incoming = st.root / ".incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    tmp = incoming / f"{uuid.uuid4()}.part"
    digest, size = hashlib.sha256(), 0
    try:
        with tmp.open("xb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise GalaxyProblem(status.HTTP_413_CONTENT_TOO_LARGE, f"larger than {limit // 1024 // 1024} MB")
                digest.update(chunk)
                f.write(chunk)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return tmp, digest.hexdigest(), size


def split_multipart(request: Request, body: Path, limit: int) -> tuple[Path, str, int, str | None]:
    """ansible-galaxy's upload form: the file (into its own incoming file: path, SHA-256, size) and the sha256
    it claims. The body is read from the disk through mmap, so a large upload doesn't sit in memory."""
    ctype = request.headers.get("content-type") or ""
    found = re.search(r'boundary="?([^";]+)"?', ctype)
    if not ctype.startswith("multipart/form-data") or found is None:
        raise GalaxyProblem(status.HTTP_400_BAD_REQUEST, "expected multipart/form-data with the file")
    delimiter = b"--" + found[1].encode()
    if not body.stat().st_size:
        raise GalaxyProblem(status.HTTP_400_BAD_REQUEST, "the form has no file")
    content: tuple[int, int] | None = None
    claimed = None
    with body.open("rb") as f, contextlib.closing(mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)) as mm:
        pos = mm.find(delimiter)
        while pos != -1:
            pos += len(delimiter)
            if mm[pos : pos + 2] == b"--":
                break  # the closing delimiter
            header_end = mm.find(b"\r\n\r\n", pos, pos + 16 * 1024)
            if header_end == -1:
                break
            headers = mm[pos:header_end].decode(errors="replace")
            start = header_end + 4
            nxt = mm.find(b"\r\n" + delimiter, start)
            if nxt == -1:
                break
            name = re.search(r'(?im)^content-disposition:.*?\bname="([^"]*)"', headers)
            encoding = re.search(r"(?im)^content-transfer-encoding:\s*(\S+)", headers)
            if encoding and encoding[1].lower() not in ("binary", "7bit", "8bit"):
                raise GalaxyProblem(status.HTTP_400_BAD_REQUEST, "send the file as binary")
            if name and name[1] == "file":
                content = (start, nxt)
            elif name and name[1] == "sha256":
                claimed = mm[start:nxt].decode(errors="replace").strip()
            pos = nxt + 2
        if content is None:
            raise GalaxyProblem(status.HTTP_400_BAD_REQUEST, "the form has no file")
        first, last = content
        chunks = (mm[i : min(i + CHUNK, last)] for i in range(first, last, CHUNK))
        tmp, sha, size = store(request.app.state.settings).receive(chunks, limit)
    return tmp, sha, size, claimed


async def upload(request: Request, org: str, session: SessionDep, who: ReaderDep):
    """ansible-galaxy collection publish: needs a user with edit on the namespace."""
    if who.user is None:
        raise GalaxyProblem(status.HTTP_403_FORBIDDEN, "a job can't publish")
    limit = max_bytes(request.app.state.settings)
    body, _sha, _size = await receive(request, limit + 64 * 1024)
    try:
        tmp, sha, size, claimed = await run_in_threadpool(split_multipart, request, body, limit)
    finally:
        body.unlink(missing_ok=True)
    if claimed and claimed != sha:
        tmp.unlink(missing_ok=True)
        raise GalaxyProblem(status.HTTP_400_BAD_REQUEST, "the file doesn't match its sha256")
    return await run_in_threadpool(_publish, request, org, session, who, tmp, sha, size)


def _publish(request: Request, org: str, session: Session, who: Reader, tmp: Path, sha: str, size: int):
    from .routes import _dispatch, commit

    try:
        o = _org(session, who, org)
    except HTTPException:
        tmp.unlink(missing_ok=True)
        raise
    if who.user is None:
        raise GalaxyProblem(status.HTTP_403_FORBIDDEN, "a job can't publish")
    try:
        v, new = publish(
            session,
            request.app.state.settings,
            tmp,
            sha,
            size,
            "publish",
            who.user,
            lambda name: _namespace(session, who, o, name, EDIT),
        )
    except HTTPException as e:
        if isinstance(e, GalaxyProblem):
            raise
        raise GalaxyProblem(e.status_code, e.detail) from None
    commit(session)
    if new:
        _dispatch(request)
    return JSONResponse(
        {"task": f"/api/library/{quote(org, safe='')}/v3/imports/collections/{v.import_job_id or v.id}/"},
        status_code=202,
    )


def import_task(org: str, task: uuid.UUID, session: SessionDep, who: ReaderDep):
    """A publication's import, as Galaxy's task: waiting, running, completed or failed (with the reason)."""
    o = _org(session, who, org)
    v = session.scalars(
        select(m.LibraryCollectionVersion).where(
            (m.LibraryCollectionVersion.import_job_id == task) | (m.LibraryCollectionVersion.id == task)
        )
    ).first()
    c = session.get(m.LibraryCollection, v.collection_id) if v is not None else None
    ns = session.get(m.LibraryNamespace, c.namespace_id) if c is not None else None
    if v is None or c is None or ns is None or ns.organization_id != o.id or VIEW not in who.caps(ns):
        raise GalaxyProblem(status.HTTP_404_NOT_FOUND, "import not found")
    job = session.get(m.Job, v.import_job_id) if v.import_job_id else None
    state = {"ok": "completed", "failed": "failed"}.get(v.state)
    if state is None:
        state = "running" if job is not None and job.status == "running" else "waiting"
    out: dict = {
        "id": str(task),
        "state": state,
        "created_at": _iso(v.created_at),
        "started_at": _iso(job.started_at) if job else None,
        "finished_at": _iso(v.imported_at) if state in ("completed", "failed") else None,
        "messages": [],
    }
    if state == "completed":
        out["messages"].append(
            {"level": "INFO", "message": f"Imported {ns.name}.{c.name} {v.version}", "time": _iso(v.imported_at)}
        )
    if state == "failed":
        reason = v.import_error or "The import failed"
        out["messages"].append({"level": "ERROR", "message": reason, "time": _iso(v.imported_at)})
        out["error"] = {"code": "import_failed", "description": f"{reason} (Glodrik job {v.import_job_id})"}
    return out


# --- roles: Galaxy's v1 API, as ansible-galaxy role install calls it ------------------------------------------


def role_download_url(base_url: str, org: str, secret_key: bytes, v: m.LibraryCollectionVersion, filename: str) -> str:
    expires = int(datetime.now(UTC).timestamp()) + ROLE_DOWNLOAD_TTL
    mac = hmac.new(secret_key, f"role-download:{v.id}:{expires}".encode(), hashlib.sha256).hexdigest()
    return f"{base_url.rstrip('/')}/api/library/{quote(org, safe='')}/v1/download/{v.id.hex}.{expires}.{mac}/{filename}"


def _public(request: Request) -> str:
    """Glodrik's address for URLs ansible-galaxy opens: the address the request came to when it came directly (its
    Host is what the client used), else GLODRIK_URL, as a proxy's Host may lack the port."""
    if "x-forwarded-for" in request.headers and request.app.state.settings.public_url:
        return request.app.state.settings.public_url
    return str(request.base_url)


def list_namespaces(request: Request, org: str, session: SessionDep, who: ReaderDep, name: str | None = None):
    """The namespaces one sees (name: that one), as Galaxy lists them: their icon's URL and SHA-256, which another
    Glodrik's sync copies."""
    o = _org(session, who, org)
    stmt = select(m.LibraryNamespace).where(m.LibraryNamespace.organization_id == o.id)
    if name is not None:
        stmt = stmt.where(m.LibraryNamespace.name == name)
    found = [ns for ns in session.scalars(stmt.order_by(m.LibraryNamespace.name)) if VIEW in who.caps(ns)]
    base = f"{_public(request).rstrip('/')}/api/library/{quote(org, safe='')}/v3/namespaces"
    return {
        "meta": {"count": len(found)},
        "links": {"first": None, "previous": None, "next": None, "last": None},
        "data": [
            {
                "name": ns.name,
                "description": ns.description,
                "avatar_url": f"{base}/{ns.name}/avatar/" if ns.avatar_sha256 else "",
                "avatar_sha256": ns.avatar_sha256,
            }
            for ns in found
        ],
    }


def namespace_avatar(request: Request, org: str, name: str, session: SessionDep, who: ReaderDep):
    from .library_avatar import avatar_response

    ns = _namespace(session, who, _org(session, who, org), name)
    if ns.avatar_sha256 is None:
        raise GalaxyProblem(status.HTTP_404_NOT_FOUND, f"namespace {name} has no icon")
    return avatar_response(request, ns)


def _roles_query(o: m.Organization):
    return (
        select(m.LibraryCollection, m.LibraryNamespace)
        .join(m.LibraryNamespace, m.LibraryNamespace.id == m.LibraryCollection.namespace_id)
        .where(
            m.LibraryNamespace.organization_id == o.id,
            m.LibraryCollection.kind == "role",
            m.LibraryCollection.latest_version.is_not(None),
        )
    )


def _role_out(request: Request, org: str, session: Session, ns: m.LibraryNamespace, c: m.LibraryCollection) -> dict:
    base = _base(request, org)
    versions = _versions(session, c)
    latest = next((v for v in versions if v.version == c.latest_version), None)
    info = (latest.manifest if latest else None) or {}
    href = f"{base}v1/roles/{c.id}/"
    return {
        "id": str(c.id),
        "url": href,
        "name": c.name,
        "namespace": ns.name,
        "username": ns.name,
        "description": c.description,
        "role_type": "ANS",
        "github_branch": "",
        "min_ansible_version": info.get("min_ansible_version"),
        "license": info.get("license"),
        "company": info.get("company"),
        "platforms": info.get("platforms") or [],
        "download_count": 0,
        "related": {"versions": f"{href}versions/"},
        "summary_fields": {
            "namespace": {"name": ns.name},
            "provider_namespace": {"name": ns.name},
            "dependencies": sorted((latest.dependencies or {}) if latest else {}),
            "tags": c.tags or [],
            "versions": [{"name": v.version, "release_date": _iso(v.imported_at)} for v in versions],
        },
        "created": _iso(c.created_at),
        "modified": _iso(c.updated_at),
    }


def list_roles(
    request: Request,
    org: str,
    session: SessionDep,
    who: ReaderDep,
    owner__username: str | None = None,
    namespace: str | None = None,
    name: str | None = None,
    page: int = 1,
    page_size: int = 50,
):
    """Roles one may see: by namespace (owner__username, as ansible-galaxy asks) and name; paged as Galaxy's v1."""
    o = _org(session, who, org)
    stmt = _roles_query(o).order_by(m.LibraryNamespace.name, m.LibraryCollection.name)
    if owner__username or namespace:
        stmt = stmt.where(m.LibraryNamespace.name == (owner__username or namespace))
    if name:
        stmt = stmt.where(m.LibraryCollection.name == name)
    rows = [(c, ns) for c, ns in session.execute(stmt).all() if VIEW in who.caps(ns)]
    page_size, page = max(1, min(page_size, 1000)), max(1, page)
    first = (page - 1) * page_size
    chosen = rows[first : first + page_size]
    query = "&".join(
        f"{k}={quote(v)}"
        for k, v in (("owner__username", owner__username), ("namespace", namespace), ("name", name))
        if v
    )
    url = f"{_base(request, org)}v1/roles/?{query + '&' if query else ''}page_size={page_size}&page="
    nxt = f"{url}{page + 1}" if first + page_size < len(rows) else None
    prev = f"{url}{page - 1}" if page > 1 else None
    return {
        "count": len(rows),
        "next": nxt,
        "next_link": nxt,
        "previous": prev,
        "previous_link": prev,
        "results": [_role_out(request, org, session, ns, c) for c, ns in chosen],
    }


def _role(session: Session, who: Reader, o: m.Organization, id: str) -> tuple[m.LibraryNamespace, m.LibraryCollection]:
    try:
        c = session.get(m.LibraryCollection, uuid.UUID(id))
    except ValueError:
        c = None
    ns = session.get(m.LibraryNamespace, c.namespace_id) if c is not None else None
    if (
        c is None
        or ns is None
        or c.kind != "role"
        or c.latest_version is None
        or ns.organization_id != o.id
        or VIEW not in who.caps(ns)
    ):
        raise GalaxyProblem(status.HTTP_404_NOT_FOUND, "role not found")
    return ns, c


def get_role(request: Request, org: str, id: str, session: SessionDep, who: ReaderDep):
    o = _org(session, who, org)
    ns, c = _role(session, who, o, id)
    return _role_out(request, org, session, ns, c)


def list_role_versions(request: Request, org: str, id: str, session: SessionDep, who: ReaderDep):
    """Every installable version, newest first, in one page; each with its signed download URL."""
    o = _org(session, who, org)
    ns, c = _role(session, who, o, id)
    key, public = request.app.state.settings.secret_key, _public(request)
    versions = _versions(session, c)
    return {
        "count": len(versions),
        "next": None,
        "next_link": None,
        "previous": None,
        "previous_link": None,
        "results": [
            {
                "id": str(v.id),
                "name": v.version,
                "version": v.version,
                "download_url": role_download_url(public, org, key, v, f"{ns.name}.{c.name}-{v.version}.tar.gz"),
                "created": _iso(v.created_at),
                "modified": _iso(v.imported_at),
            }
            for v in versions
        ],
    }


def download_role(request: Request, org: str, signed: str, filename: str, session: SessionDep):
    """A role version's tarball by its signed URL, without a token."""
    found = SIGNED_RE.match(signed)
    if found is None or int(found[2]) < datetime.now(UTC).timestamp():
        raise GalaxyProblem(status.HTTP_404_NOT_FOUND, "not found, or the link expired: install again")
    vid, expires = uuid.UUID(found[1]), int(found[2])
    want = hmac.new(
        request.app.state.settings.secret_key, f"role-download:{vid}:{expires}".encode(), hashlib.sha256
    ).hexdigest()
    v = session.get(m.LibraryCollectionVersion, vid) if hmac.compare_digest(want, found[3]) else None
    st = store(request.app.state.settings)
    if v is None or v.state != "ok" or not st.exists(v.sha256):
        raise GalaxyProblem(status.HTTP_404_NOT_FOUND, "not found, or the link expired: install again")
    return StreamingResponse(
        st.chunks(v.sha256),
        media_type="application/gzip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Content-Length": str(v.size)},
    )


for root in ("", "api/"):
    router.add_api_route(f"/{root}", discovery, methods=["GET"])
    router.add_api_route(f"/{root}v3/collections/", list_collections, methods=["GET"])
    router.add_api_route(f"/{root}v3/collections/{{namespace}}/{{name}}/", get_collection, methods=["GET"])
    router.add_api_route(f"/{root}v3/collections/{{namespace}}/{{name}}/versions/", list_versions, methods=["GET"])
    router.add_api_route(
        f"/{root}v3/collections/{{namespace}}/{{name}}/versions/{{version}}/", get_version, methods=["GET"]
    )
    router.add_api_route(f"/{root}v3/artifacts/collections/", upload, methods=["POST"])
    router.add_api_route(f"/{root}v3/imports/collections/{{task}}/", import_task, methods=["GET"])
    router.add_api_route(f"/{root}v3/namespaces/", list_namespaces, methods=["GET"])
    router.add_api_route(f"/{root}v3/namespaces/{{name}}/avatar/", namespace_avatar, methods=["GET"])
    router.add_api_route(f"/{root}v1/roles/", list_roles, methods=["GET"])
    router.add_api_route(f"/{root}v1/roles/{{id}}/", get_role, methods=["GET"])
    router.add_api_route(f"/{root}v1/roles/{{id}}/versions/", list_role_versions, methods=["GET"])
router.add_api_route("/download/{filename}", download, methods=["GET"])
router.add_api_route("/v1/download/{signed}/{filename}", download_role, methods=["GET"])
