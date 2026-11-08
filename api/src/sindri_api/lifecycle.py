"""Finishing jobs: what a worker reports (POST /api/internal/jobs/{id}/finish) and what the API decides
for jobs whose worker went quiet (timeouts). See docs: design/projects.md.

finish() changes the job, and for a sync its project and the jobs waiting for it, in the caller's
transaction; publish() does what has to wait for the commit: announcing a successful sync, so workers
copy the project's clone. Jobs released from waiting are dispatched afterwards (dispatch.py).
"""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from . import models as m
from . import queue

log = logging.getLogger("sindri.lifecycle")

GRACE = timedelta(seconds=60)  # past a job's timeout before the API gives up on its worker


@dataclass
class Finished:
    released: list[uuid.UUID] = field(default_factory=list)  # waiting jobs now pending
    synced: dict | None = None  # {"project_id", "revision", "source"} after a successful sync


def finish(session, job: m.Job, status: str, *, rc: int | None = None, ee_digest: str | None = None,
           scope: list | None = None, error: str | None = None, event_count: int | None = None,
           revision: str | None = None, playbooks: list | None = None, submodules: list | None = None,
           source: str | None = None, content: str | None = None) -> Finished:
    """job is locked by the caller and still pending or running."""
    done = Finished()
    job.status, job.rc, job.ee_digest, job.error = status, rc, ee_digest, error
    job.scope, job.event_count = scope or [], event_count
    job.finished_at = datetime.now(UTC)
    if job.kind != "project_sync":
        return done
    submodules = submodules or []
    job.project_revision, job.project_submodules, job.project_source = revision, submodules, source
    job.project_content_revision = content if revision else None
    project = session.get(m.Project, job.project_id, with_for_update=True) if job.project_id else None
    ok = status == "successful" and revision is not None
    if project is not None and project.sync_job_id == job.id:
        project.sync_status = status
        if ok:
            project.revision, project.playbooks = revision, playbooks or []
            project.submodules, project.synced_at = submodules, job.finished_at
            project.content_revision = job.project_content_revision
    # After the project's lock (above): a launch waiting for this sync has committed by now.
    waiting = session.scalars(select(m.Job).where(m.Job.sync_job_id == job.id, m.Job.status == "waiting")
                              .order_by(m.Job.created_at).with_for_update()).all()
    for w in waiting:
        if ok:
            w.project_revision, w.project_submodules, w.status = revision, submodules, "pending"
            w.project_content_revision = job.project_content_revision
            done.released.append(w.id)
        else:
            w.status, w.finished_at = "error", job.finished_at
            w.error = f"the project sync before this job ended {status} (job {job.id})"
    if ok and job.project_id is not None:
        done.synced = {"project_id": str(job.project_id), "revision": revision, "source": source or ""}
    return done


def publish(v, keys: queue.Keys, done: Finished) -> None:
    """Announces a successful sync; the jobs it released are dispatched by the caller (dispatch.py)."""
    if done.synced is not None:
        queue.announce_sync(v, keys, done.synced)


def reap(sessions, v, keys: queue.Keys, now: datetime | None = None) -> int:
    """Fails running jobs a grace period past their timeout: their worker died or lost the API.
    Several API instances may run this; locked rows are skipped."""
    now = now or datetime.now(UTC)
    count = 0
    with sessions() as session:
        timeout = func.make_interval(0, 0, 0, 0, 0, 0, m.Job.timeout_seconds)
        overdue = session.scalars(
            select(m.Job).where(m.Job.status == "running", m.Job.timeout_seconds > 0,
                                m.Job.started_at + timeout < now - GRACE)
            .with_for_update(skip_locked=True)).all()
        results = []
        for job in overdue:
            results.append(finish(session, job, "error",
                                  error=f"timed out: no result from worker {job.worker} within "
                                        f"{job.timeout_seconds} s"))
            count += 1
        session.commit()
    for done in results:
        publish(v, keys, done)
    return count


class Reaper(threading.Thread):
    def __init__(self, sessions, v, keys: queue.Keys, interval: float = 30.0) -> None:
        super().__init__(name="sindri-reaper", daemon=True)
        self.sessions, self.v, self.keys, self.interval = sessions, v, keys, interval
        self.stopping = threading.Event()

    def run(self) -> None:
        while not self.stopping.is_set():
            try:
                if n := reap(self.sessions, self.v, self.keys):
                    log.warning("failed %d jobs past their timeout", n)
            except Exception:  # noqa: BLE001 - keep the thread alive, retry
                log.exception("reaper failed, retrying")
            self.stopping.wait(self.interval)

    def stop(self) -> None:
        self.stopping.set()
