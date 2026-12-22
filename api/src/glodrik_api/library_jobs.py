# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Getting content into the Library (docs: design/library.md#getting-content-in): publishing and uploading a
collection or role tarball, the import job that checks it, and a remote source's sync job.

publish() takes a tarball the API received: it reads MANIFEST.json (nothing of the collection runs in the API),
files the version as "importing" under its namespace and collection, keeps the file by its SHA-256 and creates a
job of kind "library_import". A worker runs the import in the management EE without network (worker:
library.py): it checks the files against the manifest, reads meta/runtime.yml, the README and every module's and
plugin's documentation with ansible-doc. finish_import() applies what it found; a failed import keeps the
version, "failed", with its job as the import log.

A role is uploaded with its name and version (meta/main.yml has neither): publish_role() files it the same way,
without its .ansible directories (a local cache), and its import reads meta/main.yml's galaxy_info and
dependencies and the README.

A version is immutable: the same namespace, name and version can't come again with other content; the same file
again changes nothing. A namespace takes either publications or syncs (LibraryNamespace.synced).

A remote source's sync (kind "library_sync") lists and downloads what's new in the management EE with network,
imports each tarball like a publication (without network), sends the tarballs (PUT
/api/internal/jobs/{id}/library-artifacts/{sha256}) and reports each version with its import as it goes (POST
/api/internal/jobs/{id}/library-versions): file_synced() files them, creating namespaces as needed, owned by the
source's owner. finish_sync() deletes what the source brought that its filters no longer pick.
"""

from __future__ import annotations

import functools
import json
import logging
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException, status
from sqlalchemy import func, select

from . import audit
from . import models as m
from .library_store import (
    ROLE_NAME_RE,
    ROLE_VERSION_RE,
    DirStore,
    Manifest,
    S3Store,
    Store,
    StoreError,
    check_role,
    drop_ansible_dirs,
    highest,
    read_manifest,
    s3_client,
    semver_key,
    version_key,
)

log = logging.getLogger("glodrik.library")

IMPORT_TIMEOUT = 900  # seconds
MAX_README = 512 * 1024
MAX_DOCS = 8 * 1024 * 1024  # characters of JSON
SOURCES = ("publish", "upload", "sync")


def store(settings) -> Store:
    st = configured_store(settings)
    if st is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "the Library has no storage configured (GLODRIK_LIBRARY_S3_BUCKET or GLODRIK_LIBRARY_DIR)",
        )
    return st


def configured_store(settings) -> Store | None:
    """The bucket if one is set, else the directory; None without either."""
    if settings.library_s3 is not None:
        incoming = (settings.library_dir or Path(tempfile.gettempdir()) / "glodrik-library") / ".incoming"
        return S3Store(
            _s3_client(settings.library_s3), settings.library_s3.bucket, settings.library_s3.prefix, incoming
        )
    if settings.library_dir is not None:
        return DirStore(settings.library_dir)
    return None


@functools.cache
def _s3_client(cfg):
    return s3_client(cfg)


def max_bytes(settings) -> int:
    return int(settings.library_max_mb * 1024 * 1024)


def refresh_collection(session, c: m.LibraryCollection) -> None:
    """The collection's or role's latest version, description and tags: of its highest imported version (a
    role's tags are galaxy_info's galaxy_tags)."""
    rows = session.execute(
        select(m.LibraryCollectionVersion.version, m.LibraryCollectionVersion.manifest).where(
            m.LibraryCollectionVersion.collection_id == c.id, m.LibraryCollectionVersion.state == "ok"
        )
    ).all()
    manifests = {v: man for v, man in rows}
    latest = highest(manifests, kind=c.kind)
    c.latest_version = latest
    info = (manifests.get(latest) or {}) if latest else {}
    c.description = str(info.get("description") or "")[:2000]
    tags = info.get("galaxy_tags" if c.kind == "role" else "tags") or []
    c.tags = [str(x)[:64] for x in tags][:20] if isinstance(tags, list) else []


def import_job(
    session, ns: m.LibraryNamespace, label: str, user: m.User | None, launched_by: str | None = None
) -> m.Job:
    job = m.Job(
        id=uuid.uuid4(),
        kind="library_import",
        template_name=label[:127],
        organization_id=ns.organization_id,
        team_id=ns.team_id,
        library_namespace_id=ns.id,
        timeout_seconds=IMPORT_TIMEOUT,
        launched_by_id=user.id if user else None,
        launched_by=user.username if user else launched_by,
        trigger="manual",
    )
    session.add(job)
    session.flush()
    return job


def _collection(session, ns: m.LibraryNamespace, name: str, kind: str = "collection") -> m.LibraryCollection:
    c = session.scalars(
        select(m.LibraryCollection)
        .where(
            m.LibraryCollection.namespace_id == ns.id,
            m.LibraryCollection.kind == kind,
            m.LibraryCollection.name == name,
        )
        .with_for_update()
    ).first()
    if c is None:
        c = m.LibraryCollection(id=uuid.uuid4(), namespace_id=ns.id, kind=kind, name=name, deprecated=False)
        session.add(c)
        session.flush()
    return c


def _existing(session, c: m.LibraryCollection, version: str) -> m.LibraryCollectionVersion | None:
    return session.scalars(
        select(m.LibraryCollectionVersion).where(
            m.LibraryCollectionVersion.collection_id == c.id, m.LibraryCollectionVersion.version == version
        )
    ).first()


def _version_fields(man: Manifest) -> dict:
    info = man.info
    return {
        "manifest": {k: v for k, v in info.items() if k not in ("namespace", "name", "version")},
        "dependencies": dict(info.get("dependencies") or {}),
    }


def publish(
    session,
    settings,
    tmp: Path,
    sha256: str,
    size: int,
    source: str,
    user: m.User,
    find_namespace,
    *,
    expect_namespace: m.LibraryNamespace | None = None,
    expect_collection: m.LibraryCollection | None = None,
) -> tuple[m.LibraryCollectionVersion, bool]:
    """Files a received tarball: (the version, whether it's new). find_namespace(name) returns the namespace the
    user may publish to (or raises 404/403). The same file again returns the version as it is. The caller
    commits and dispatches the import job; the received file (tmp) is gone afterwards either way."""
    try:
        try:
            man = read_manifest(tmp)
        except StoreError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
        if expect_namespace is not None and man.namespace != expect_namespace.name:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Namespace doesn't match: the file is {man.fqcn}, not in {expect_namespace.name}",
            )
        if expect_collection is not None and man.name != expect_collection.name:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Collection doesn't match: the file is {man.fqcn}, not {expect_collection.name}",
            )
        ns = expect_namespace or find_namespace(man.namespace)
        session.refresh(ns, with_for_update=True)
        if ns.synced:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"the namespace {ns.name} is filled by syncs from a remote source: nothing can be published there",
            )
        c = _collection(session, ns, man.name)
        found = _existing(session, c, man.version)
        if found is not None:
            if found.sha256 == sha256:
                return found, False
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Version already exists: {man.fqcn} {man.version} was published with other content",
            )
        store(settings).keep(tmp, sha256)
    finally:
        tmp.unlink(missing_ok=True)
    job = import_job(session, ns, f"{man.fqcn} {man.version}", user)
    v = m.LibraryCollectionVersion(
        id=uuid.uuid4(),
        collection_id=c.id,
        version=man.version,
        state="importing",
        source=source,
        sha256=sha256,
        size=size,
        import_job_id=job.id,
        published_by_id=user.id,
        published_by=user.username,
        **_version_fields(man),
    )
    session.add(v)
    audit.record(
        session,
        "collection.published",
        "collection",
        c.id,
        f"{man.fqcn} {man.version}",
        {"how": source, "sha256": sha256, "size": size, "job": str(job.id)},
        organization_id=ns.organization_id,
        team_id=ns.team_id,
        parent=("namespace", ns.id),
    )
    return v, True


def publish_role(
    session,
    settings,
    tmp: Path,
    sha256: str,
    size: int,
    source: str,
    user: m.User,
    ns: m.LibraryNamespace,
    name: str,
    version: str,
) -> tuple[m.LibraryCollectionVersion, bool]:
    """Files a received role tarball as version of the role name in ns, as publish() does a collection's."""
    try:
        if not ROLE_NAME_RE.match(name):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Invalid role name {name!r}")
        if not ROLE_VERSION_RE.match(version):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Invalid version {version!r}")
        try:
            check_role(tmp)
            sha256, size = drop_ansible_dirs(tmp) or (sha256, size)
        except StoreError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
        session.refresh(ns, with_for_update=True)
        if ns.synced:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"the namespace {ns.name} is filled by syncs from a remote source: nothing can be published there",
            )
        c = _collection(session, ns, name, "role")
        found = _existing(session, c, version)
        if found is not None:
            if found.sha256 == sha256:
                return found, False
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Version already exists: {ns.name}.{name} {version} was published with other content",
            )
        store(settings).keep(tmp, sha256)
    finally:
        tmp.unlink(missing_ok=True)
    job = import_job(session, ns, f"{ns.name}.{name} {version}", user)
    v = m.LibraryCollectionVersion(
        id=uuid.uuid4(),
        collection_id=c.id,
        version=version,
        state="importing",
        source=source,
        sha256=sha256,
        size=size,
        import_job_id=job.id,
        published_by_id=user.id,
        published_by=user.username,
        manifest={},
        dependencies={},
    )
    session.add(v)
    audit.record(
        session,
        "role.published",
        "role",
        c.id,
        f"{ns.name}.{name} {version}",
        {"how": source, "sha256": sha256, "size": size, "job": str(job.id)},
        organization_id=ns.organization_id,
        team_id=ns.team_id,
        parent=("namespace", ns.id),
    )
    return v, True


def _apply_import(v: m.LibraryCollectionVersion, result: dict | None, ok: bool, error: str | None) -> None:
    result = result or {}
    if ok and result.get("ok"):
        v.state, v.import_error = "ok", None
        v.requires_ansible = (str(result["requires_ansible"])[:255] or None) if result.get("requires_ansible") else None
        v.readme = str(result.get("readme") or "")[:MAX_README]
        contents = result.get("contents") or []
        v.contents = [
            {k: str(x.get(k) or "")[:500] for k in ("content_type", "name", "description")}
            for x in contents[:5000]
            if isinstance(x, dict)
        ]
        docs = result.get("docs") or {}
        v.docs = docs if isinstance(docs, dict) and len(json.dumps(docs)) <= MAX_DOCS else {}
        # A role's: what its meta/main.yml says (a collection's came from MANIFEST.json before).
        if isinstance(result.get("manifest"), dict) and len(json.dumps(result["manifest"])) <= MAX_README:
            v.manifest = result["manifest"]
        deps = result.get("dependencies")
        if isinstance(deps, dict) and all(isinstance(k, str) and isinstance(x, str) for k, x in deps.items()):
            v.dependencies = dict(list(deps.items())[:200])
    else:
        v.state = "failed"
        v.import_error = (str(result.get("error") or error or "The import failed"))[:2000]
    v.imported_at = datetime.now(UTC)


def finish_import(session, job: m.Job, result: dict | None) -> None:
    """The import job ended: its version is imported or failed. A failed job's reason is the import's."""
    v = session.scalars(
        select(m.LibraryCollectionVersion).where(m.LibraryCollectionVersion.import_job_id == job.id).with_for_update()
    ).first()
    if v is None:
        if job.status == "successful":
            job.status, job.error = "failed", "the version was deleted while it was imported"
        return
    ok = job.status == "successful"
    if ok and not (result or {}).get("ok"):
        job.status = "failed"
        ok = False
    _apply_import(v, result, ok, job.error)
    if not ok and not job.error:
        job.error = v.import_error
    c = session.get(m.LibraryCollection, v.collection_id, with_for_update=True)
    if c is not None:
        refresh_collection(session, c)


def delete_version(
    session, settings, v: m.LibraryCollectionVersion, why: dict | None = None, drop_empty: bool = False
) -> str | None:
    """Deletes the version; its collection stays without versions, unless drop_empty (a sync removing what its
    filters no longer pick). Returns the tarball's SHA-256 if nothing else holds it, for the caller to remove
    after the commit (remove_file)."""
    c = session.get(m.LibraryCollection, v.collection_id, with_for_update=True)
    ns = session.get(m.LibraryNamespace, c.namespace_id) if c else None
    sha = v.sha256
    if c is not None and ns is not None:
        audit.record(
            session,
            f"{c.kind}.version_deleted",
            c.kind,
            c.id,
            f"{ns.name}.{c.name} {v.version}",
            {"sha256": sha, "state": v.state, **(why or {})},
            organization_id=ns.organization_id,
            team_id=ns.team_id,
            parent=("namespace", ns.id),
        )
    session.delete(v)
    session.flush()
    if c is not None:
        left = session.scalar(
            select(func.count())
            .select_from(m.LibraryCollectionVersion)
            .where(m.LibraryCollectionVersion.collection_id == c.id)
        )
        if not left and drop_empty:
            session.delete(c)
        else:
            refresh_collection(session, c)
    return None if held(session, sha) else sha


def held(session, sha: str) -> bool:
    """Whether a version still holds the tarball."""
    return bool(
        session.scalar(
            select(func.count()).select_from(m.LibraryCollectionVersion).where(m.LibraryCollectionVersion.sha256 == sha)
        )
    )


def delete_collection(session, c: m.LibraryCollection, ns: m.LibraryNamespace) -> list[str]:
    """Deletes the collection or role with all its versions; returns the tarballs nothing else holds, for the
    caller to remove after the commit (remove_file)."""
    versions = session.scalars(
        select(m.LibraryCollectionVersion).where(m.LibraryCollectionVersion.collection_id == c.id).with_for_update()
    ).all()
    if any(v.state == "importing" for v in versions):
        raise HTTPException(status.HTTP_409_CONFLICT, "a version is still being imported")
    audit.record(
        session,
        f"{c.kind}.deleted",
        c.kind,
        c.id,
        f"{ns.name}.{c.name}",
        {"versions": sorted((v.version for v in versions), key=lambda x: version_key(c.kind, x))},
        organization_id=ns.organization_id,
        team_id=ns.team_id,
        parent=("namespace", ns.id),
    )
    shas = {v.sha256 for v in versions}
    for v in versions:
        session.delete(v)
    session.delete(c)
    session.flush()
    return [sha for sha in shas if not held(session, sha)]


def delete_failed(sessions, days: int, settings) -> int:
    """Failed imports older than the job output's retention (days; 0 keeps them), with their files if nothing
    else holds them."""
    from datetime import timedelta

    if days <= 0:
        return 0
    before = datetime.now(UTC) - timedelta(days=days)
    with sessions() as session:
        old = session.scalars(
            select(m.LibraryCollectionVersion).where(
                m.LibraryCollectionVersion.state == "failed", m.LibraryCollectionVersion.created_at < before
            )
        ).all()
        shas = [delete_version(session, None, v) for v in old]
        session.commit()
    for sha in shas:
        remove_file(settings, sha)
    return len(old)


def remove_file(settings, sha: str | None) -> None:
    st = configured_store(settings) if settings is not None else None
    if sha and st is not None:
        try:
            st.delete(sha)
        except (OSError, BotoCoreError, ClientError) as e:
            log.warning("couldn't remove %s from the Library's storage: %s", sha, e)


# --- remote sources ------------------------------------------------------------------------------------------


def sync_job(
    session, src: m.LibraryRemoteSource, user: m.User | None, trigger: str = "manual", launched_by: str | None = None
) -> m.Job:
    """A pending sync of the source; the source's row is locked by the caller."""
    job = m.Job(
        id=uuid.uuid4(),
        kind="library_sync",
        template_name=src.name,
        organization_id=src.organization_id,
        team_id=src.team_id,
        library_remote_source_id=src.id,
        timeout_seconds=src.timeout_seconds,
        launched_by_id=user.id if user else None,
        launched_by=user.username if user else launched_by,
        trigger=trigger,
    )
    session.add(job)
    session.flush()
    src.sync_job_id, src.sync_status = job.id, "pending"
    return job


def have(session, src: m.LibraryRemoteSource, kind: str = "collection") -> dict[str, list[str]]:
    """What the source's organization's Library already has, by collection or role: the sync skips those
    versions."""
    rows = session.execute(
        select(m.LibraryNamespace.name, m.LibraryCollection.name, m.LibraryCollectionVersion.version)
        .join(m.LibraryCollection, m.LibraryCollection.namespace_id == m.LibraryNamespace.id)
        .join(m.LibraryCollectionVersion, m.LibraryCollectionVersion.collection_id == m.LibraryCollection.id)
        .where(m.LibraryNamespace.organization_id == src.organization_id, m.LibraryCollection.kind == kind)
    ).all()
    out: dict[str, list[str]] = {}
    for ns, name, version in rows:
        out.setdefault(f"{ns}.{name}", []).append(version)
    return out


def synced(session, src: m.LibraryRemoteSource, kind: str = "collection") -> dict[str, dict[str, str | None]]:
    """What the source brought, by collection or role, with each version's requires_ansible: the sync names
    those its filters no longer pick."""
    rows = session.execute(
        select(
            m.LibraryNamespace.name,
            m.LibraryCollection.name,
            m.LibraryCollectionVersion.version,
            m.LibraryCollectionVersion.requires_ansible,
        )
        .join(m.LibraryCollection, m.LibraryCollection.namespace_id == m.LibraryNamespace.id)
        .join(m.LibraryCollectionVersion, m.LibraryCollectionVersion.collection_id == m.LibraryCollection.id)
        .where(
            m.LibraryCollectionVersion.remote_source_id == src.id,
            m.LibraryCollectionVersion.state != "importing",
            m.LibraryCollection.kind == kind,
        )
    ).all()
    out: dict[str, dict[str, str | None]] = {}
    for ns, name, version, requires in rows:
        out.setdefault(f"{ns}.{name}", {})[version] = requires if kind == "collection" else None
    return out


def avatars(session, src: m.LibraryRemoteSource) -> dict[str, str | None]:
    """The namespaces whose icon the source's sync may set, with their icon's SHA-256: those it names or brought
    versions into (dependencies too) that take syncs and whose icon wasn't uploaded."""
    names = {str(e.get("name") or "").split(".")[0] for e in [*(src.collections or []), *(src.roles or [])]}
    names.discard("")
    existing = {
        ns.name: ns
        for ns in session.scalars(
            select(m.LibraryNamespace).where(m.LibraryNamespace.organization_id == src.organization_id)
        )
    }
    filled = session.scalars(
        select(m.LibraryNamespace.name)
        .join(m.LibraryCollection, m.LibraryCollection.namespace_id == m.LibraryNamespace.id)
        .join(m.LibraryCollectionVersion, m.LibraryCollectionVersion.collection_id == m.LibraryCollection.id)
        .where(m.LibraryCollectionVersion.remote_source_id == src.id)
        .distinct()
    )
    out: dict[str, str | None] = {}
    for name in names | set(filled):
        ns = existing.get(name)
        if ns is None or (ns.synced and ns.avatar_source != "upload"):
            out[name] = ns.avatar_sha256 if ns is not None else None
    return out


def _file_avatars(session, st: Store | None, src: m.LibraryRemoteSource, entries: list) -> list[str]:
    """Sets the icons the sync brought on its namespaces (synced, not uploaded); returns the files to remove."""
    from .library_avatar import MAX_BYTES, set_avatar, sniff

    shas: list[str] = []
    for e in entries[:200]:
        if not isinstance(e, dict):
            continue
        sha, name = str(e.get("sha256") or ""), str(e.get("namespace") or "")
        if st is None or not _valid_sha(sha) or not st.exists(sha):
            continue
        shas.append(sha)
        if st.size(sha) > MAX_BYTES:
            continue
        data = b"".join(st.chunks(sha))
        ns = session.scalars(
            select(m.LibraryNamespace)
            .where(m.LibraryNamespace.organization_id == src.organization_id, m.LibraryNamespace.name == name)
            .with_for_update()
        ).first()
        if ns is None or not ns.synced or ns.avatar_source == "upload" or sniff(data) is None:
            continue
        set_avatar(ns, data, "sync")
    held = set(
        session.scalars(select(m.LibraryCollectionVersion.sha256).where(m.LibraryCollectionVersion.sha256.in_(shas)))
    )
    return [sha for sha in shas if sha not in held]


def _remove_unpicked(session, settings, src: m.LibraryRemoteSource, job: m.Job, entries: list) -> tuple[list[str], int]:
    """Deletes what the sync names as no longer picked, if this source brought it; returns the files nothing
    else holds and how many versions went."""
    shas: list[str] = []
    removed = 0
    for e in entries[:10000]:
        if not isinstance(e, dict):
            continue
        fqcn, version = str(e.get("name") or ""), str(e.get("version") or "")
        kind = "role" if e.get("kind") == "role" else "collection"
        if fqcn.count(".") != 1:
            continue
        ns_name, name = fqcn.split(".")
        v = session.scalars(
            select(m.LibraryCollectionVersion)
            .join(m.LibraryCollection, m.LibraryCollection.id == m.LibraryCollectionVersion.collection_id)
            .join(m.LibraryNamespace, m.LibraryNamespace.id == m.LibraryCollection.namespace_id)
            .where(
                m.LibraryNamespace.organization_id == src.organization_id,
                m.LibraryNamespace.name == ns_name,
                m.LibraryCollection.name == name,
                m.LibraryCollection.kind == kind,
                m.LibraryCollectionVersion.version == version,
                m.LibraryCollectionVersion.remote_source_id == src.id,
                m.LibraryCollectionVersion.state != "importing",
            )
        ).first()
        if v is None:
            continue
        removed += 1
        if sha := delete_version(
            session, settings, v, {"how": "sync", "source": src.name, "job": str(job.id)}, drop_empty=True
        ):
            shas.append(sha)
    return shas, removed


def _sync_namespace(session, src: m.LibraryRemoteSource, name: str) -> m.LibraryNamespace | None:
    """The namespace a synced collection goes in, created for the source's owner if needed; None if it takes
    publications."""
    ns = session.scalars(
        select(m.LibraryNamespace)
        .where(m.LibraryNamespace.organization_id == src.organization_id, m.LibraryNamespace.name == name)
        .with_for_update()
    ).first()
    if ns is None:
        ns = m.LibraryNamespace(
            id=uuid.uuid4(),
            organization_id=src.organization_id,
            team_id=src.team_id,
            name=name,
            description="",
            links=[],
            synced=True,
        )
        session.add(ns)
        session.flush()
    return ns if ns.synced else None


def _git_namespace(session, src: m.LibraryRemoteSource, name: str, job: m.Job) -> tuple[m.LibraryNamespace | None, str]:
    """A git source's role goes in a namespace that takes publications, as an upload by whoever started the sync
    would: created for the source's owner if needed. A schedule's sync runs for the source's owner (no user): only
    into a namespace of that owner. (None, why) if it can't."""
    from .access import EDIT, Access

    ns = session.scalars(
        select(m.LibraryNamespace)
        .where(m.LibraryNamespace.organization_id == src.organization_id, m.LibraryNamespace.name == name)
        .with_for_update()
    ).first()
    if ns is None:
        ns = m.LibraryNamespace(
            id=uuid.uuid4(),
            organization_id=src.organization_id,
            team_id=src.team_id,
            name=name,
            description="",
            links=[],
            synced=False,
        )
        session.add(ns)
        session.flush()
        return ns, ""
    if ns.synced:
        return None, f"the namespace {name} is filled by syncs from Galaxy servers: nothing can be published there"
    if job.launched_by_id is None and job.trigger == "schedule":
        if ns.team_id != src.team_id:
            return (
                None,
                f"the namespace {name} has another owner than the remote source: a schedule may not publish there",
            )
        return ns, ""
    user = session.get(m.User, job.launched_by_id) if job.launched_by_id else None
    if user is None or user.disabled or EDIT not in Access(session, user).owned("namespace", ns):
        who = user.username if user else job.launched_by or "the sync's starter"
        return None, f"{who} may not publish to the namespace {name}"
    return ns, ""


def file_synced(session, settings, job: m.Job, entries: list) -> None:
    """Files versions a running or finishing sync brought, each with its import, in a namespace that takes syncs,
    and adds them to the job's library_result and warnings. The worker reports each version once its tarball is
    sent, so the sync holds none of them; the source's row is locked here."""
    src = (
        session.get(m.LibraryRemoteSource, job.library_remote_source_id, with_for_update=True)
        if job.library_remote_source_id
        else None
    )
    if src is None:
        if entries:
            job.status, job.error = "failed", "the remote source was removed while it synced"
        return
    imported = failed = refused = 0
    names: list[str] = []
    roles: list[str] = []
    st = configured_store(settings) if settings is not None else None
    touched: dict[uuid.UUID, m.LibraryCollection] = {}
    warnings: list[str] = []
    for e in entries[:10000]:
        if not isinstance(e, dict):
            continue
        fqcn, version, sha = str(e.get("name") or ""), str(e.get("version") or ""), str(e.get("sha256") or "")
        kind = "role" if e.get("kind") == "role" else "collection"
        if fqcn.count(".") != 1:
            continue
        ns_name, name = fqcn.split(".")
        if kind == "role":
            if not (ROLE_NAME_RE.match(ns_name) and ROLE_NAME_RE.match(name) and ROLE_VERSION_RE.match(version)):
                continue
        elif semver_key(version)[0] < 0:
            continue
        if st is None or not _valid_sha(sha) or not st.exists(sha):
            refused += 1
            warnings.append(f"{fqcn} {version}: the file didn't arrive")
            continue
        if src.kind == "git":
            ns, why = _git_namespace(session, src, ns_name, job)
        else:
            ns = _sync_namespace(session, src, ns_name)
            why = f"the namespace {ns_name} takes publications, not syncs"
        if ns is None:
            refused += 1
            warnings.append(f"{fqcn} {version}: {why}")
            continue
        c = _collection(session, ns, name, kind)
        if _existing(session, c, version) is not None:
            continue
        info: dict = e["manifest"] if isinstance(e.get("manifest"), dict) else {}
        v = m.LibraryCollectionVersion(
            id=uuid.uuid4(),
            collection_id=c.id,
            version=version,
            state="importing",
            source="sync",
            sha256=sha,
            size=int(e.get("size") or 0),
            import_job_id=job.id,
            remote_source_id=src.id,
            remote_source_name=src.name,
            manifest={k: v for k, v in info.items() if k not in ("namespace", "name", "version")},
            dependencies=dict(info.get("dependencies") or {}) if isinstance(info.get("dependencies"), dict) else {},
        )
        session.add(v)
        _apply_import(v, e["import"] if isinstance(e.get("import"), dict) else None, True, None)
        if v.state == "ok":
            imported += 1
        else:
            failed += 1
        listed = roles if kind == "role" else names
        if fqcn not in listed:
            listed.append(fqcn)
        touched[c.id] = c
        audit.record(
            session,
            f"{kind}.published",
            kind,
            c.id,
            f"{fqcn} {version}",
            {"how": "sync", "source": src.name, "sha256": sha, "size": v.size, "job": str(job.id)},
            organization_id=ns.organization_id,
            team_id=ns.team_id,
            parent=("namespace", ns.id),
        )
    for c in touched.values():
        refresh_collection(session, c)
    done = dict(job.library_result or {})
    for k, n in (("imported", imported), ("failed", failed), ("refused", refused)):
        done[k] = int(done.get(k) or 0) + n
    for k, added in (("collections", names), ("roles", roles)):
        done[k] = list(dict.fromkeys([*(done.get(k) or []), *added]))[:200]
    job.library_result = done
    job.warnings = list(dict.fromkeys([*(job.warnings or []), *warnings]))[:50]


def finish_sync(session, settings, job: m.Job, result: dict | None) -> list[str]:
    """Files what the sync still reports (file_synced; the worker reports each version as it goes); after a
    successful sync, deletes what the source brought that its filters no longer pick. The job's library_result
    counts them; the source shows its last sync. Returns the files nothing holds any more, for the caller to
    remove after the commit."""
    file_synced(session, settings, job, [e for e in ((result or {}).get("versions") or [])[:10000]])
    src = (
        session.get(m.LibraryRemoteSource, job.library_remote_source_id, with_for_update=True)
        if job.library_remote_source_id
        else None
    )
    st = configured_store(settings) if settings is not None else None
    shas: list[str] = []
    removed = 0
    if src is not None and job.status == "successful":
        shas, removed = _remove_unpicked(session, settings, src, job, (result or {}).get("remove") or [])
        seen = (result or {}).get("seen")
        if src.kind == "git" and isinstance(seen, dict):
            src.git_seen = _seen(seen)
    if src is not None:
        shas += _file_avatars(session, st, src, (result or {}).get("avatars") or [])
    done = dict(job.library_result or {})
    job.library_result = {
        "imported": int(done.get("imported") or 0),
        "failed": int(done.get("failed") or 0),
        "refused": int(done.get("refused") or 0),
        "removed": removed,
        "collections": done.get("collections") or [],
        "roles": done.get("roles") or [],
    }
    # The worker sends the sync's warnings with the job too: each once.
    warnings = [str(w)[:2000] for w in (result or {}).get("warnings") or []]
    job.warnings = list(dict.fromkeys([*(job.warnings or []), *warnings]))[:50]
    if src is not None and src.sync_job_id == job.id:
        src.sync_status = job.status
        src.sync_error = None if job.status == "successful" else (job.error or None)
        if job.status == "successful":
            src.synced_at = job.finished_at
    return shas


def _seen(seen: dict) -> dict:
    """What a git sync found at each version ({version: {commit, roles}}), as far as it's well formed."""
    out = {}
    for version, at in list(seen.items())[:5000]:
        if not (isinstance(version, str) and ROLE_VERSION_RE.match(version) and isinstance(at, dict)):
            continue
        roles = at.get("roles")
        if not isinstance(roles, list):
            continue
        out[version] = {
            "commit": str(at.get("commit") or "")[:64],
            "roles": [r for r in roles if isinstance(r, str) and r.count(".") == 1][:500],
        }
    return out


def _valid_sha(sha: str) -> bool:
    return len(sha) == 64 and all(ch in "0123456789abcdef" for ch in sha)
