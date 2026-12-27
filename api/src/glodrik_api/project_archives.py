# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A git project's commits for the workers that didn't sync them.

Only the worker that synced a commit has it in its clone. The others get a job's commit from the API: a tar.gz of
what the job's directory gets (the commit, its submodules and the LFS files the sync worker has), kept in the
Library's storage (library_store.py) by SHA-256.

The heartbeat answer of the worker that synced a commit lists the archives to make (wanted), and that worker makes
and sends them (PUT /api/internal/projects/{id}/archives/{commit}):

- commits that jobs in zones wait for (dispatch.py): their workers connect only out, so there is no other way;
- with several workers in the main zone, each project's current commit, right after its sync: any of them can then
  run its jobs, also when the one that synced it is down.

An archive stays while workers keep its commit (retention.py) and goes with its project.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, exists, func, or_, select

from . import models as m
from . import retention
from .app import SessionDep, Worker

log = logging.getLogger("glodrik.project_archives")

MAX_BYTES = 4 << 30  # a commit with its LFS files and installed collections: from workers only
WANTED_PER_BEAT = 5


def needed(job: m.Job) -> str | None:
    """The commit a job extracts: its content commit if the sync made one, else the synced commit."""
    return job.project_content_revision or job.project_revision


def available(session, project_id, revision: str, cache: dict) -> bool:
    key = ("archive", project_id, revision)
    if key not in cache:
        cache[key] = session.get(m.ProjectArchive, (project_id, revision)) is not None
    return cache[key]


def _synced_by(worker: str, project_id, revision):
    J = m.Job
    return exists().where(
        J.kind == "project_sync",
        J.status == "successful",
        J.worker == worker,
        J.project_id == project_id,
        or_(J.project_revision == revision, J.project_content_revision == revision),
    )


def _others_need_it(session, worker: m.Worker, offline_seconds: float) -> bool:
    """Whether another online worker of the main zone runs playbooks and doesn't copy this one's clones."""
    from .dispatch import PLAYBOOKS, live_workers

    return any(
        w.name != worker.name
        and w.zone_id is None
        and w.role in PLAYBOOKS
        and not (w.role == "playbooks" and worker.source)
        for w in live_workers(session, offline_seconds, datetime.now(UTC))
    )


def _current(session, worker: m.Worker, limit: int) -> list[dict]:
    """The projects' current commits this worker synced that have no archive yet, in any order: one that can't be
    made doesn't hold up the others."""
    P, A = m.Project, m.ProjectArchive
    commit = func.coalesce(P.content_revision, P.revision)
    return [
        {
            "project_id": p.id,
            "revision": p.content_revision or p.revision,
            "submodules": p.submodules or [],
            "lfs": p.lfs,
        }
        for p in session.scalars(
            select(P)
            .where(
                P.kind == "git",
                P.revision.is_not(None),
                ~exists().where(A.project_id == P.id, A.revision == commit),
                _synced_by(worker.name, P.id, commit),
            )
            .order_by(func.random())
            .limit(limit)
        )
    ]


def wanted(session, worker: m.Worker, offline_seconds: float) -> list[dict]:
    """The archives this worker should make, of commits it synced itself: those jobs in zones wait for, then the
    projects' current commits if other workers of the main zone need them."""
    if worker.zone_id is not None:
        return []
    out = _waited_for(session, worker)
    if len(out) < WANTED_PER_BEAT and _others_need_it(session, worker, offline_seconds):
        listed = {(a["project_id"], a["revision"]) for a in out}
        current = _current(session, worker, WANTED_PER_BEAT)
        out += [a for a in current if (a["project_id"], a["revision"]) not in listed]
    return out[:WANTED_PER_BEAT]


def _waited_for(session, worker: m.Worker) -> list[dict]:
    """The commits jobs in zones wait for."""
    J = m.Job
    rows = session.execute(
        select(J.project_id, J.project_revision, J.project_content_revision, J.project_submodules)
        .where(
            J.status == "pending",
            J.zone_id.is_not(None),
            J.project_id.is_not(None),
            J.project_revision.is_not(None),
        )
        .order_by(J.created_at)
        .limit(200)
    ).all()
    out: list[dict] = []
    seen: set = set()
    for pid, revision, content, submodules in rows:
        commit = content or revision
        if (pid, commit) in seen or session.get(m.ProjectArchive, (pid, commit)) is not None:
            continue
        seen.add((pid, commit))
        if not session.scalar(select(_synced_by(worker.name, pid, commit))):
            continue
        project = session.get(m.Project, pid)
        if project is None or project.kind != "git":
            continue
        out.append({"project_id": pid, "revision": commit, "submodules": submodules or [], "lfs": bool(project.lfs)})
        if len(out) >= WANTED_PER_BEAT:
            break
    return out


def known_commit(session, project_id, revision: str) -> bool:
    """Whether a job of the project has the commit: archives are made for jobs only."""
    J = m.Job
    return bool(
        session.scalar(
            select(
                exists().where(
                    J.project_id == project_id,
                    or_(J.project_revision == revision, J.project_content_revision == revision),
                )
            )
        )
    )


def record(session, project_id: uuid.UUID, revision: str, sha256: str, size: int) -> str | None:
    """Files the archive; returns the SHA-256 of a file it replaces that nothing else holds, to remove."""
    old = session.get(m.ProjectArchive, (project_id, revision))
    replaced = old.sha256 if old is not None and old.sha256 != sha256 else None
    if old is None:
        session.add(m.ProjectArchive(project_id=project_id, revision=revision, sha256=sha256, size=size))
    else:
        old.sha256, old.size = sha256, size
    session.flush()
    if replaced and _held(session, replaced):
        replaced = None
    return replaced


def _held(session, sha256: str) -> bool:
    return bool(session.scalar(select(exists().where(m.ProjectArchive.sha256 == sha256))))


def prune(session, retention_days: int) -> list[str]:
    """Removes the archives of commits workers no longer keep, and of projects gone or local now; returns the
    files nothing holds any more, for the caller to remove after the commit."""
    keep = retention.keep_commits(session, retention_days)
    gone = [
        a
        for a in session.scalars(select(m.ProjectArchive))
        if a.project_id not in keep or a.revision not in keep[a.project_id]
    ]
    if not gone:
        return []
    for a in gone:
        session.execute(
            delete(m.ProjectArchive).where(
                m.ProjectArchive.project_id == a.project_id, m.ProjectArchive.revision == a.revision
            )
        )
    session.flush()
    return sorted({a.sha256 for a in gone if not _held(session, a.sha256)})


def prune_all(sessions, settings) -> int:
    """The maintenance thread's hourly cleanup (summaries.Maintenance)."""
    from .library_jobs import remove_file

    with sessions() as session:
        files = prune(session, settings.commit_retention_days)
        session.commit()
    for sha in files:
        remove_file(settings, sha)
    return len(files)


# --- the workers' endpoints -------------------------------------------------------------------------------------

router = APIRouter(prefix="/api/internal", dependencies=[Worker])
REVISION_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")


def _commit(revision: str) -> str:
    if not REVISION_RE.match(revision):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "not a commit")
    return revision


@router.put("/projects/{project_id}/archives/{revision}", status_code=204)
async def put_archive(project_id: uuid.UUID, revision: str, request: Request, session: SessionDep):
    """A commit's archive a worker made because its heartbeat's answer asked for it (wanted):
    kept if its SHA-256 (header X-Glodrik-SHA256) matches."""
    from .galaxy import receive
    from .library_jobs import remove_file, store

    settings = request.app.state.settings
    _commit(revision)
    expected = request.headers.get("x-glodrik-sha256", "")
    if not known_commit(session, project_id, revision):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no job of the project has this commit")
    st = store(settings)
    tmp, sha, size = await receive(request, MAX_BYTES)
    if sha != expected:
        tmp.unlink(missing_ok=True)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "the file doesn't match its SHA-256")
    st.keep(tmp, sha)
    replaced = record(session, project_id, revision, sha, size)
    session.commit()
    remove_file(settings, replaced)
    request.app.state.dispatcher.wake()
    return Response(status_code=204)


@router.get("/projects/{project_id}/archives/{revision}")
def get_archive(project_id: uuid.UUID, revision: str, request: Request, session: SessionDep):
    """A commit's archive, for a worker that didn't sync it, with its SHA-256 (header X-Glodrik-SHA256)."""
    from .library_jobs import store

    archive = session.get(m.ProjectArchive, (project_id, _commit(revision)))
    st = store(request.app.state.settings)
    if archive is None or not st.exists(archive.sha256):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no archive of this commit")
    return StreamingResponse(
        st.chunks(archive.sha256),
        media_type="application/gzip",
        headers={"X-Glodrik-SHA256": archive.sha256, "Content-Length": str(archive.size)},
    )
