# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Library: Glodrik's own place for Ansible collections and roles, installed with
ansible-galaxy (galaxy.py) and filled by publishing, uploading and syncing from remote sources (library_jobs.py).
Roles are kept as collections are (LibraryCollection.kind "role"): the endpoints under /collections take kind.

Namespaces are owned by an organization or a team like credentials, and shared with teams the same way; their
collections and versions belong to them. Seeing a namespace (view) is installing from it; edit publishes, uploads,
deprecates (a note: ansible-galaxy warns, installs go on) and deletes. A collection is deleted on its own, also
when it has no version left. Names follow Galaxy's rules and are unique per organization, as each organization
has a Library URL of its own. A namespace's name can't change and it can only be deleted while it holds no
collection.

Remote sources are owned the same way, without grants of their own: edit on the owner creates and changes them,
use on it syncs.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, cast, column, func, select, true
from sqlalchemy.dialects.postgresql import JSONB
from starlette.concurrency import run_in_threadpool

from . import models as m
from . import schemas as s
from .access import EDIT, USE, VIEW
from .app import AccessDep, CurrentSession, SessionDep, SignedIn, Worker
from .library_avatar import MAX_BYTES as AVATAR_MAX
from .library_avatar import avatar_response, set_avatar, sniff
from .library_jobs import (
    delete_collection,
    delete_version,
    file_synced,
    max_bytes,
    publish,
    publish_role,
    refresh_collection,
    remove_file,
    store,
    sync_job,
)
from .library_store import meets, version_key

router = APIRouter(prefix="/api")
user = APIRouter(dependencies=[SignedIn])
internal = APIRouter(prefix="/internal", dependencies=[Worker])

KIND = "namespace"
REMOTE = "remote_source"


def _counts(session, namespaces: list[m.LibraryNamespace]) -> None:
    """collection_count, role_count and latest_at (the newest imported version) of each."""
    C, V = m.LibraryCollection, m.LibraryCollectionVersion
    ids = [n.id for n in namespaces]
    counts = {
        (ns, kind): n
        for ns, kind, n in session.execute(
            select(C.namespace_id, C.kind, func.count()).where(C.namespace_id.in_(ids)).group_by(C.namespace_id, C.kind)
        ).all()
    }
    latest = dict(
        session.execute(
            select(C.namespace_id, func.max(V.imported_at))
            .join(V, V.collection_id == C.id)
            .where(C.namespace_id.in_(ids), V.state == "ok")
            .group_by(C.namespace_id)
        ).all()
    )
    for n in namespaces:
        n.collection_count, n.role_count = counts.get((n.id, "collection"), 0), counts.get((n.id, "role"), 0)
        n.latest_at = latest.get(n.id)


def _namespace(session, acc, id: uuid.UUID, cap: str) -> m.LibraryNamespace:
    from .routes import _owned

    ns = _owned(session, acc, KIND, id, cap)
    _counts(session, [ns])
    return ns


# --- namespaces ----------------------------------------------------------------------------------------------


@user.get("/namespaces", response_model=list[s.NamespaceOut])
def list_namespaces(
    session: SessionDep, acc: AccessDep, organization: uuid.UUID | None = None, team: uuid.UUID | None = None
):
    from .routes import _list_owned

    namespaces = _list_owned(session, acc, KIND, organization, team)
    _counts(session, namespaces)
    return namespaces


@user.post("/namespaces", response_model=s.NamespaceOut, status_code=201)
def create_namespace(body: s.NamespaceIn, session: SessionDep, acc: AccessDep):
    """Needs edit where it goes."""
    from .routes import _done, _owner, commit

    ns = m.LibraryNamespace(
        id=uuid.uuid4(),
        name=body.name,
        description=body.description,
        links=[link.model_dump() for link in body.links],
        synced=False,
        **_owner(session, acc, body),
    )
    session.add(ns)
    commit(session, unique="a namespace of this name already exists in the organization")
    _counts(session, [ns])
    return _done(acc, KIND, ns)


@user.get("/namespaces/{id}", response_model=s.NamespaceOut)
def get_namespace(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return _namespace(session, acc, id, VIEW)


@user.patch("/namespaces/{id}", response_model=s.NamespaceOut)
def update_namespace(id: uuid.UUID, body: s.NamespacePatch, session: SessionDep, acc: AccessDep):
    """Needs edit; moving it to another owner needs edit there too."""
    from .routes import _done, _move_owner, _no_nulls, commit

    ns = _namespace(session, acc, id, EDIT)
    _no_nulls(body, "description", "links")
    _move_owner(session, acc, ns, body)
    if "description" in body.model_fields_set:
        ns.description = body.description or ""
    if "links" in body.model_fields_set:
        ns.links = [link.model_dump() for link in body.links or []]
    commit(session)
    return _done(acc, KIND, ns)


@user.delete("/namespaces/{id}", status_code=204)
def delete_namespace(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Needs edit, and only while it holds no collection or role."""
    from .routes import delete

    return delete(
        session,
        _namespace(session, acc, id, EDIT),
        "it still holds collections or roles: delete them first",
    )


@user.get("/namespaces/{id}/avatar")
def get_namespace_avatar(id: uuid.UUID, request: Request, session: SessionDep, acc: AccessDep):
    """The namespace's icon, for everyone who sees it."""
    ns = _namespace(session, acc, id, VIEW)
    if ns.avatar_sha256 is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "the namespace has no icon")
    return avatar_response(request, ns)


@user.put("/namespaces/{id}/avatar", response_model=s.NamespaceOut)
async def put_namespace_avatar(id: uuid.UUID, request: Request, found: CurrentSession, session: SessionDep):
    """The body, an image (PNG, JPEG, GIF, WebP or SVG) of at most 512 KB, as the namespace's icon; syncs keep
    it. Needs edit."""
    if int(request.headers.get("content-length") or 0) > AVATAR_MAX:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "larger than 512 KB")
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > AVATAR_MAX:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "larger than 512 KB")
    if sniff(data) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "not a PNG, JPEG, GIF, WebP or SVG image")
    return await run_in_threadpool(_set_avatar, id, found.user, session, data)


@user.delete("/namespaces/{id}/avatar", response_model=s.NamespaceOut)
def delete_namespace_avatar(id: uuid.UUID, found: CurrentSession, session: SessionDep):
    """Removes the icon; a synced namespace gets its source's again with the next sync. Needs edit."""
    return _set_avatar(id, found.user, session, None)


def _set_avatar(id: uuid.UUID, current_user, session, data: bytes | None):
    from .access import Access
    from .routes import _done, commit

    acc = Access(session, current_user)
    ns = _namespace(session, acc, id, EDIT)
    set_avatar(ns, data, "upload")
    commit(session)
    _counts(session, [ns])
    return _done(acc, KIND, ns)


@user.get("/namespaces/{id}/history", response_model=s.AuditOut)
def namespace_history(
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    topic: Literal["access", "notifications"] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """The namespace's changes, its collections' and its access, newest first (topic: only its access or its
    notifications). For everyone who sees it."""
    from .routes import _history, _own_and_grants

    _namespace(session, acc, id, VIEW)
    return _history(session, _own_and_grants(KIND, id, topic, parts=("collection", "role")), limit, offset)


@user.post("/namespaces/{id}/upload", response_model=s.CollectionVersionOut, status_code=201)
async def upload(
    id: uuid.UUID, request: Request, found: CurrentSession, session: SessionDep, collection: uuid.UUID | None = None
):
    """A collection tarball (the body, as ansible-galaxy collection build makes it) into the namespace; with
    collection, it must be that one. Needs edit on the namespace. The same file again changes nothing (200)."""
    from .galaxy import receive

    limit = max_bytes(request.app.state.settings)
    try:
        tmp, sha, size = await receive(request, limit)
    except HTTPException as e:
        raise HTTPException(e.status_code, e.detail) from None
    return await run_in_threadpool(_upload, request, id, collection, found.user, session, tmp, sha, size)


def _upload(request, id, collection, current_user, session, tmp, sha, size):
    from .access import Access
    from .routes import _dispatch, commit

    acc = Access(session, current_user)
    try:
        ns = _namespace(session, acc, id, EDIT)
        c = None
        if collection is not None:
            c = session.get(m.LibraryCollection, collection)
            if c is None or c.namespace_id != ns.id:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "collection not found")
    except HTTPException:
        tmp.unlink(missing_ok=True)
        raise
    v, new = publish(
        session,
        request.app.state.settings,
        tmp,
        sha,
        size,
        "upload",
        current_user,
        lambda _name: ns,
        expect_namespace=ns,
        expect_collection=c,
    )
    commit(session)
    if new:
        _dispatch(request)
    session.refresh(v)
    return (
        v
        if new
        else Response(s.CollectionVersionOut.model_validate(v).model_dump_json(), 200, media_type="application/json")
    )


RoleName = Annotated[str, Query(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]
RoleVersion = Annotated[str, Query(pattern=r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,127}$")]


@user.post("/namespaces/{id}/roles", response_model=s.CollectionVersionOut, status_code=201)
async def upload_role(
    id: uuid.UUID, name: RoleName, version: RoleVersion, request: Request, found: CurrentSession, session: SessionDep
):
    """A role's tarball (the body: the role's directory, as git archive or GitHub's tarballs have it) as version
    of the role name in the namespace. Needs edit on the namespace. The same file again changes nothing (200)."""
    from .galaxy import receive

    limit = max_bytes(request.app.state.settings)
    try:
        tmp, sha, size = await receive(request, limit)
    except HTTPException as e:
        raise HTTPException(e.status_code, e.detail) from None
    return await run_in_threadpool(_upload_role, request, id, name, version, found.user, session, tmp, sha, size)


def _upload_role(request, id, name, version, current_user, session, tmp, sha, size):
    from .access import Access
    from .routes import _dispatch, commit

    try:
        ns = _namespace(session, Access(session, current_user), id, EDIT)
    except HTTPException:
        tmp.unlink(missing_ok=True)
        raise
    v, new = publish_role(
        session, request.app.state.settings, tmp, sha, size, "upload", current_user, ns, name, version
    )
    commit(session)
    if new:
        _dispatch(request)
    session.refresh(v)
    return (
        v
        if new
        else Response(s.CollectionVersionOut.model_validate(v).model_dump_json(), 200, media_type="application/json")
    )


# --- collections ---------------------------------------------------------------------------------------------


def _visible_namespaces(session, acc, organization: uuid.UUID | None, team: uuid.UUID | None):
    """{namespace id: (namespace, caps)} of those the user sees."""
    from .routes import _owned_filter

    stmt = _owned_filter(select(m.LibraryNamespace), m.LibraryNamespace, organization, team)
    out = {}
    for ns in session.scalars(stmt):
        caps = acc.owned(KIND, ns)
        if VIEW in caps:
            out[ns.id] = (ns, caps)
    return out


def _collection_out(c: m.LibraryCollection, ns: m.LibraryNamespace, caps, count: int = 0) -> dict:
    return {
        "id": c.id,
        "kind": c.kind,
        "namespace_id": ns.id,
        "namespace": ns.name,
        "name": c.name,
        "latest_version": c.latest_version,
        "description": c.description,
        "tags": c.tags or [],
        "deprecated": c.deprecated,
        "synced": ns.synced,
        "namespace_avatar": ns.avatar_sha256,
        "version_count": count,
        "created_at": c.created_at,
        "updated_at": c.updated_at,
        "organization_id": ns.organization_id,
        "team_id": ns.team_id,
        "shared_team_ids": ns.shared_team_ids,
        "access": sorted(caps),
    }


def _counts_by_collection(session, ids) -> dict:
    V = m.LibraryCollectionVersion
    return dict(
        session.execute(
            select(V.collection_id, func.count()).where(V.collection_id.in_(ids)).group_by(V.collection_id)
        ).all()
    )


@user.get("/collections", response_model=list[s.CollectionOut])
def list_collections(
    session: SessionDep,
    acc: AccessDep,
    organization: uuid.UUID | None = None,
    team: uuid.UUID | None = None,
    namespace: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    kind: Literal["collection", "role"] = "collection",
):
    """The collections (or roles: kind) of the namespaces one sees. q: in names, the description, tags and the
    names of the latest version's modules, plugins and roles."""
    seen = _visible_namespaces(session, acc, organization, team)
    if namespace is not None:
        seen = {k: v for k, v in seen.items() if k == namespace}
    if not seen:
        return []
    C, V = m.LibraryCollection, m.LibraryCollectionVersion
    stmt = select(C).where(C.namespace_id.in_(list(seen)), C.kind == kind)
    if q:
        like = f"%{q.strip().lower()}%"
        ns_names = [ns.id for ns, _ in seen.values() if q.strip().lower() in ns.name]
        contents = select(V.collection_id).where(
            V.collection_id == C.id, V.version == C.latest_version, func.lower(V.contents.cast(m.Text)).like(like)
        )
        stmt = stmt.where(
            func.lower(C.name).like(like)
            | func.lower(C.description).like(like)
            | func.lower(C.tags.cast(m.Text)).like(like)
            | C.namespace_id.in_(ns_names)
            | contents.exists()
        )
    found = session.scalars(stmt).all()
    counts = _counts_by_collection(session, [c.id for c in found])
    out = [_collection_out(c, seen[c.namespace_id][0], seen[c.namespace_id][1], counts.get(c.id, 0)) for c in found]
    return sorted(out, key=lambda x: (x["namespace"], x["name"]))


@user.get("/collection-roles", response_model=list[s.CollectionRoleOut])
def list_collection_roles(
    session: SessionDep,
    acc: AccessDep,
    organization: uuid.UUID | None = None,
    team: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
):
    """The roles in the latest version of the collections one sees, for the Roles page beside the standalone
    roles. q: in the role's or collection's name and the role's description."""
    seen = _visible_namespaces(session, acc, organization, team)
    if not seen:
        return []
    C, V = m.LibraryCollection, m.LibraryCollectionVersion
    item = func.jsonb_array_elements(V.contents).table_valued(column("value", JSONB)).alias("item")
    rows = session.execute(
        select(C, item.c.value)
        .join(V, (V.collection_id == C.id) & (V.version == C.latest_version))
        .join(item, true())
        .where(
            C.namespace_id.in_(list(seen)),
            C.kind == "collection",
            item.c.value["content_type"].astext == "role",
        )
    ).all()
    counts = _counts_by_collection(session, list({c.id for c, _ in rows}))
    needle = (q or "").strip().lower()
    out = []
    for c, entry in rows:
        ns, caps = seen[c.namespace_id]
        name, description = str(entry.get("name") or ""), str(entry.get("description") or "")
        if needle and not any(needle in x.lower() for x in (f"{ns.name}.{c.name}.{name}", description)):
            continue
        out.append(
            {
                **_collection_out(c, ns, caps, counts.get(c.id, 0)),
                "collection_id": c.id,
                "collection": c.name,
                "name": name,
                "description": description,
            }
        )
    return sorted(out, key=lambda x: (x["namespace"], x["collection"], x["name"]))


def _collection(session, acc, id: uuid.UUID, cap: str) -> tuple[m.LibraryCollection, m.LibraryNamespace, frozenset]:
    from .access import need

    c = session.get(m.LibraryCollection, id)
    ns = session.get(m.LibraryNamespace, c.namespace_id) if c is not None else None
    caps = acc.owned(KIND, ns) if ns is not None else frozenset()
    if c is None or ns is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "collection not found")
    need(caps, cap, "collection")
    return c, ns, caps


def _versions(session, c: m.LibraryCollection) -> list[m.LibraryCollectionVersion]:
    found = session.scalars(
        select(m.LibraryCollectionVersion).where(m.LibraryCollectionVersion.collection_id == c.id)
    ).all()
    return sorted(found, key=lambda v: version_key(c.kind, v.version), reverse=True)


@user.get("/collections/{id}", response_model=s.CollectionDetailOut)
def get_collection(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """With every version, newest first."""
    c, ns, caps = _collection(session, acc, id, VIEW)
    versions = _versions(session, c)
    return {**_collection_out(c, ns, caps, len(versions)), "versions": versions}


@user.patch("/collections/{id}", response_model=s.CollectionOut)
def update_collection(id: uuid.UUID, body: s.CollectionPatch, session: SessionDep, acc: AccessDep):
    """Deprecated or not: ansible-galaxy warns when it installs a deprecated collection. Needs edit."""
    from .routes import _no_nulls, commit

    c, ns, caps = _collection(session, acc, id, EDIT)
    _no_nulls(body, "deprecated")
    if body.deprecated is not None and body.deprecated != c.deprecated:
        from . import audit

        c.deprecated = body.deprecated
        audit.record(
            session,
            f"{c.kind}.deprecated" if c.deprecated else f"{c.kind}.undeprecated",
            c.kind,
            c.id,
            f"{ns.name}.{c.name}",
            organization_id=ns.organization_id,
            team_id=ns.team_id,
            parent=("namespace", ns.id),
        )
    commit(session)
    return _collection_out(c, ns, caps, len(_versions(session, c)))


@user.delete("/collections/{id}", status_code=204)
def remove_collection(id: uuid.UUID, request: Request, session: SessionDep, acc: AccessDep):
    """Needs edit: the collection or role with all its versions; 409 while one is being imported. Projects that
    installed it keep their content commit."""
    from .routes import commit

    c, ns, _caps = _collection(session, acc, id, EDIT)
    shas = delete_collection(session, c, ns)
    commit(session)
    for sha in shas:
        remove_file(request.app.state.settings, sha)
    return Response(status_code=204)


@user.get("/collections/{id}/history", response_model=s.AuditOut)
def collection_history(
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """The collection's entries (publications, deprecation, deleted versions), newest first. For everyone who sees
    it."""
    from .routes import _history

    _collection(session, acc, id, VIEW)
    A = m.AuditEntry
    return _history(session, and_(A.object_type.in_(("collection", "role")), A.object_id == str(id)), limit, offset)


@user.get("/collections/{id}/used-by", response_model=list[s.UsedByOut])
def collection_used_by(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """The projects one sees whose last sync installed the collection (or role) from requirements, and which
    version."""
    c, ns, _caps = _collection(session, acc, id, VIEW)
    fqcn = f"{ns.name}.{c.name}"
    out = []
    projects = session.scalars(
        select(m.Project).where(m.Project.organization_id == ns.organization_id, m.Project.catalog.is_not(None))
    )
    for p in projects:
        for item in (p.catalog or {}).get("roles" if c.kind == "role" else "collections") or []:
            if item.get("name") == fqcn and item.get("source") == "requirements":
                if VIEW in acc.owned("project", p):
                    out.append(
                        {
                            "project_id": p.id,
                            "project_name": p.name,
                            "version": item.get("version"),
                            "synced_at": p.synced_at,
                        }
                    )
                break
    return sorted(out, key=lambda x: x["project_name"].lower())


@user.get("/collections/{id}/dependents", response_model=list[s.DependentOut])
def collection_dependents(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """The collections (or roles) one sees in the organization's Library whose latest version depends on this
    one."""
    c, ns, _caps = _collection(session, acc, id, VIEW)
    fqcn = f"{ns.name}.{c.name}"
    seen = _visible_namespaces(session, acc, ns.organization_id, None)
    C, V = m.LibraryCollection, m.LibraryCollectionVersion
    rows = session.execute(
        select(C, V)
        .join(V, (V.collection_id == C.id) & (V.version == C.latest_version))
        .where(C.namespace_id.in_(list(seen)), C.kind == c.kind, cast(V.dependencies, JSONB).has_key(fqcn))
    ).all()
    out = [
        {
            "collection_id": x.id,
            "name": f"{seen[x.namespace_id][0].name}.{x.name}",
            "version": v.version,
            "requires": str(v.dependencies.get(fqcn)),
        }
        for x, v in rows
    ]
    return sorted(out, key=lambda x: x["name"])


def _version(session, acc, id: uuid.UUID, cap: str):
    v = session.get(m.LibraryCollectionVersion, id)
    if v is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "version not found")
    c, ns, caps = _collection(session, acc, v.collection_id, cap)
    return v, c, ns, caps


@user.get("/collection-versions/{id}", response_model=s.CollectionVersionDetailOut)
def get_version(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """The version's page: README, contents, dependencies, each linked if it's in the organization's Library (a
    role's: roles; a role's dependency without a namespace is a role beside it, and stays unlinked)."""
    v, c, ns, _caps = _version(session, acc, id, VIEW)
    seen = _visible_namespaces(session, acc, ns.organization_id, None)
    by_name = {ns2.name: ns2 for ns2, _ in seen.values()}
    deps = []
    for name, spec in (v.dependencies or {}).items():
        dep = {"name": name, "version": str(spec), "collection_id": None, "satisfied": False}
        ns_name, _, coll = name.partition(".")
        if (dns := by_name.get(ns_name)) is not None:
            found = session.scalars(
                select(m.LibraryCollection).where(
                    m.LibraryCollection.namespace_id == dns.id,
                    m.LibraryCollection.kind == c.kind,
                    m.LibraryCollection.name == coll,
                )
            ).first()
            if found is not None:
                dep["collection_id"] = found.id
                dep["satisfied"] = any(
                    x.state == "ok"
                    and (
                        x.version == str(spec) or str(spec) in ("*", "")
                        if c.kind == "role"
                        else meets(x.version, str(spec))
                    )
                    for x in _versions(session, found)
                )
        deps.append(dep)
    out = s.CollectionVersionOut.model_validate(v).model_dump()
    return {**out, "manifest": v.manifest, "readme": v.readme, "contents": v.contents, "dependencies": deps}


@user.get("/collection-versions/{id}/docs/{content_type}/{name}")
def version_docs(id: uuid.UUID, content_type: str, name: str, session: SessionDep, acc: AccessDep) -> dict:
    """The documentation ansible-doc gave for one module or plugin of the version (empty if none)."""
    v, _c, _ns, _caps = _version(session, acc, id, VIEW)
    return ((v.docs or {}).get(content_type) or {}).get(name) or {}


@user.get("/collection-versions/{id}/download")
def download_version(id: uuid.UUID, request: Request, session: SessionDep, acc: AccessDep):
    v, c, ns, _caps = _version(session, acc, id, VIEW)
    st = store(request.app.state.settings)
    if not st.exists(v.sha256):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "the file isn't in the Library's storage")
    filename = f"{ns.name}{'.' if c.kind == 'role' else '-'}{c.name}-{v.version}.tar.gz"
    return StreamingResponse(
        st.chunks(v.sha256),
        media_type="application/gzip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Content-Length": str(v.size)},
    )


@user.delete("/collection-versions/{id}", status_code=204)
def remove_version(id: uuid.UUID, request: Request, session: SessionDep, acc: AccessDep):
    """Needs edit. The collection stays, also without versions; projects that installed it keep their content
    commit."""
    from .routes import commit

    v, _c, _ns, _caps = _version(session, acc, id, EDIT)
    if v.state == "importing":
        raise HTTPException(status.HTTP_409_CONFLICT, "the version is still being imported")
    sha = delete_version(session, request.app.state.settings, v)
    commit(session)
    remove_file(request.app.state.settings, sha)
    return Response(status_code=204)


# --- remote sources ------------------------------------------------------------------------------------------


def _remote(session, acc, id: uuid.UUID, cap: str) -> m.LibraryRemoteSource:
    from .routes import _owned

    return _owned(session, acc, REMOTE, id, cap)


def _remote_refs(session, acc, src: m.LibraryRemoteSource, body, current: m.LibraryRemoteSource | None = None):
    """The credentials and project a source names: of the right kind, in the organization, with use on them."""
    from .routes import use_ref

    if "project_id" in body.model_fields_set:
        project = use_ref(
            session,
            acc,
            "project",
            body.project_id,
            "project_id",
            src.organization_id,
            current=current.project_id if current is not None else None,
        )
        if project is not None and project.kind != "git":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "project_id: not a git project")
        src.project_id = body.project_id
    login = "scm" if src.kind == "git" else "galaxy"
    for field, kind in (("credential_id", login), ("proxy_credential_id", "proxy"), ("ca_credential_id", "ca")):
        if field not in body.model_fields_set:
            continue
        cid = getattr(body, field)
        cred = use_ref(
            session,
            acc,
            "credential",
            cid,
            field,
            src.organization_id,
            current=getattr(current, field) if current is not None else None,
        )
        if cred is not None and cred.kind != kind:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: not a {kind} credential")
        setattr(src, field, cid)
    if "zone_id" in body.model_fields_set:
        from .routes import _zone_ref

        _zone_ref(session, body.zone_id)


def _role_entries(roles: list[dict]) -> list[dict]:
    """Roles to sync as stored: {name, version}, and a git source's path where it has one."""
    return [{k: v for k, v in r.items() if k != "path" or v} for r in roles]


def _check_remote(session, acc, src: m.LibraryRemoteSource) -> None:
    """What a source of its kind needs: a Galaxy server's URL or a credential, whose server it is; a git
    repository through a project or its own URL and connection, with its roles and the namespaces they go in: ones
    that take publications and the user may publish to."""
    from .schemas import GALAXY_URL_RE, GIT_URL_RE

    def bad(text: str):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, text)

    if src.kind == "galaxy":
        if src.credential_id is not None:
            if src.url:
                bad("url: the credential's server is used")
        elif not GALAXY_URL_RE.match(src.url):
            bad("url: a Galaxy server's address (http or https), or a Galaxy credential")
        if src.project_id is not None:
            bad("project_id: only for a git repository")
        if src.git_mode != "tags" or src.git_tag or src.git_branch:
            bad("git_mode, git_tag and git_branch: only for a git repository")
        if any(r.get("path") for r in src.roles):
            bad("roles: a path only for a git repository")
        return
    if src.project_id is not None:
        if src.url or src.credential_id or src.proxy_credential_id or src.ca_credential_id or src.skip_tls_verify:
            bad("url, credentials and certificate validation: the project's are used")
    elif not GIT_URL_RE.match(src.url):
        bad("url: a git repository's address, or a project")
    if src.collections:
        bad("collections: a git repository holds roles")
    if not src.roles:
        bad("roles: a role (namespace.name) or a namespace for every role in roles/")
    if any(r.get("version") for r in src.roles):
        bad("roles: no version; the tags or the branch's commits are the versions")
    if src.git_mode == "tags" and src.git_branch:
        bad("git_branch: only when the versions come from a branch")
    if src.git_mode == "branch" and (src.git_tag or src.version_regex or src.prereleases):
        bad("git_tag, version_regex and prereleases: only when the versions come from tags")
    for name in sorted({r["name"].split(".")[0] for r in src.roles}):
        ns = session.scalars(
            select(m.LibraryNamespace).where(
                m.LibraryNamespace.organization_id == src.organization_id, m.LibraryNamespace.name == name
            )
        ).first()
        if ns is not None and ns.synced:
            bad(f"roles: the namespace {ns.name} is filled by syncs from Galaxy servers")
        if ns is not None and EDIT not in acc.owned("namespace", ns):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"roles: you may not publish to the namespace {ns.name}")


@user.get("/remote-sources", response_model=list[s.RemoteSourceOut])
def list_remote_sources(
    session: SessionDep, acc: AccessDep, organization: uuid.UUID | None = None, team: uuid.UUID | None = None
):
    from .routes import _list_owned, _sync_started

    return _sync_started(session, _list_owned(session, acc, REMOTE, organization, team))


@user.get("/remote-sources/sync-activity", response_model=list[s.DayFigures])
def remote_sources_sync_activity(
    session: SessionDep,
    acc: AccessDep,
    start: datetime,
    end: datetime,
    tz: str = "UTC",
    organization: uuid.UUID | None = None,
    team: uuid.UUID | None = None,
    by_source: bool = False,
):
    """The remote sources list's sync activity, as the projects list's: the syncs of the sources the user can see
    between start and end, per day in tz, by how they ended. by_source: per day and source (object_id)."""
    from .routes import _list_owned, _sync_activity

    ids = [x.id for x in _list_owned(session, acc, REMOTE, organization, team)]
    return _sync_activity(
        session,
        m.Job.kind == "library_sync",
        m.Job.library_remote_source_id.in_(ids),
        start=start,
        end=end,
        tz=tz,
        by=m.Job.library_remote_source_id if by_source else None,
    )


@user.post("/remote-sources", response_model=s.RemoteSourceOut, status_code=201)
def create_remote_source(body: s.RemoteSourceIn, session: SessionDep, acc: AccessDep):
    """Needs edit where it goes."""
    from .routes import _done, _owner, commit

    fields = body.model_dump(
        exclude={"organization_id", "team_id", "credential_id", "proxy_credential_id", "ca_credential_id"}
    )
    fields.pop("project_id")
    fields["roles"] = _role_entries(fields["roles"])
    src = m.LibraryRemoteSource(id=uuid.uuid4(), **fields, **_owner(session, acc, body))
    _remote_refs(session, acc, src, body)
    _check_remote(session, acc, src)
    session.add(src)
    commit(session, unique="a remote source of this name already exists here")
    return _done(acc, REMOTE, src)


@user.get("/remote-sources/{id}", response_model=s.RemoteSourceOut)
def get_remote_source(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return _remote(session, acc, id, VIEW)


@user.patch("/remote-sources/{id}", response_model=s.RemoteSourceOut)
def update_remote_source(id: uuid.UUID, body: s.RemoteSourcePatch, session: SessionDep, acc: AccessDep):
    from .routes import _done, _move_owner, _no_nulls, commit

    src = _remote(session, acc, id, EDIT)
    _no_nulls(
        body,
        "name",
        "description",
        "url",
        "skip_tls_verify",
        "proxy_direct",
        "collections",
        "roles",
        "git_mode",
        "prereleases",
        "dependencies",
        "timeout_seconds",
    )
    _move_owner(session, acc, src, body)
    where = (src.url, src.project_id, src.roles)
    before = m.LibraryRemoteSource(
        project_id=src.project_id,
        credential_id=src.credential_id,
        proxy_credential_id=src.proxy_credential_id,
        ca_credential_id=src.ca_credential_id,
    )
    _remote_refs(session, acc, src, body, before)
    refs = {"team_id", "project_id", "credential_id", "proxy_credential_id", "ca_credential_id"}
    for field in body.model_fields_set - refs:
        value = getattr(body, field)
        if field == "roles":
            value = _role_entries([x.model_dump() for x in value])
        elif field == "collections":
            value = [x.model_dump() for x in value]
        setattr(src, field, value)
    _check_remote(session, acc, src)
    if (src.url, src.project_id, src.roles) != where:
        src.git_seen = {}  # another repository or other roles: look at every version again
    commit(session, unique="a remote source of this name already exists here")
    return _done(acc, REMOTE, src)


@user.delete("/remote-sources/{id}", status_code=204)
def delete_remote_source(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Needs edit. What it synced stays in the Library."""
    from .routes import delete

    src = _remote(session, acc, id, EDIT)
    if src.sync_status in ("pending", "running"):
        raise HTTPException(status.HTTP_409_CONFLICT, "it's syncing: cancel the sync first")
    return delete(session, src, "it's still in use")


@user.get("/remote-sources/{id}/history", response_model=s.AuditOut)
def remote_source_history(
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    topic: Literal["access", "schedules", "notifications"] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """The remote source's changes and syncs, newest first (topic: only its schedules or notifications). For
    everyone who sees it."""
    from .routes import _history, _own_and_grants

    _remote(session, acc, id, VIEW)
    return _history(session, _own_and_grants(REMOTE, id, topic), limit, offset)


@user.post("/remote-sources/{id}/sync", response_model=s.JobOut, status_code=201)
def sync_remote_source(id: uuid.UUID, request: Request, found: CurrentSession, session: SessionDep, acc: AccessDep):
    """Sync now: a job of kind library_sync. Needs use; one sync of a source at a time."""
    from .routes import _dispatch, commit

    src = _remote(session, acc, id, USE)
    session.refresh(src, with_for_update=True)
    if src.sync_status in ("pending", "running") and src.sync_job_id is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "it's syncing already")
    if not src.collections and not src.roles:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "name the collections or roles to sync first")
    job = sync_job(session, src, found.user)
    commit(session)
    _dispatch(request, session, job)
    return job


# --- the worker ----------------------------------------------------------------------------------------------


@internal.get("/jobs/{id}/library-artifact")
def worker_artifact(id: uuid.UUID, request: Request, session: SessionDep):
    """The tarball an import job checks."""
    v = session.scalars(
        select(m.LibraryCollectionVersion).where(m.LibraryCollectionVersion.import_job_id == id)
    ).first()
    st = store(request.app.state.settings)
    if v is None or not st.exists(v.sha256):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such version (deleted?)")
    return StreamingResponse(st.chunks(v.sha256), media_type="application/gzip")


@internal.put("/jobs/{id}/library-artifacts/{sha256}", status_code=204)
async def worker_put_artifact(id: uuid.UUID, sha256: str, request: Request, session: SessionDep):
    """A tarball a sync downloaded, before it reports the version: kept if its SHA-256 matches."""
    from .galaxy import receive

    job = session.get(m.Job, id)
    if job is None or job.kind != "library_sync" or job.status != "running":
        raise HTTPException(status.HTTP_409_CONFLICT, "not a running sync of the Library")
    if len(sha256) != 64 or any(ch not in "0123456789abcdef" for ch in sha256):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "not a SHA-256")
    tmp, sha, _size = await receive(request, max_bytes(request.app.state.settings))
    if sha != sha256:
        tmp.unlink(missing_ok=True)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "the file doesn't match its SHA-256")
    store(request.app.state.settings).keep(tmp, sha)
    return Response(status_code=204)


@internal.post("/jobs/{id}/library-versions", status_code=204)
def worker_synced_versions(id: uuid.UUID, body: s.SyncedVersions, request: Request, session: SessionDep):
    """Versions a running sync imported, each with its import, after their tarballs (file_synced): filed right
    away, so neither the worker nor the job's end holds them all."""
    job = session.get(m.Job, id, with_for_update=True)
    if job is None or job.kind != "library_sync" or job.status != "running":
        raise HTTPException(status.HTTP_409_CONFLICT, "not a running sync of the Library")
    if job.library_remote_source_id is None or session.get(m.LibraryRemoteSource, job.library_remote_source_id) is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "the remote source was removed while it synced")
    file_synced(session, request.app.state.settings, job, body.versions)
    session.commit()
    return Response(status_code=204)


router.include_router(user)
router.include_router(internal)

__all__ = ["refresh_collection", "router"]
