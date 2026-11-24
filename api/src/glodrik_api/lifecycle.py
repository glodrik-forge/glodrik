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
from sqlalchemy.exc import IntegrityError

from . import inventories, queue
from . import models as m

log = logging.getLogger("glodrik.lifecycle")

GRACE = timedelta(seconds=60)  # past a job's timeout before the API gives up on its worker
CANCEL_GRACE = timedelta(seconds=60)  # after a cancel request before the API cancels without the worker


@dataclass
class Finished:
    released: list[uuid.UUID] = field(default_factory=list)  # waiting jobs now pending
    synced: dict | None = None  # {"project_id", "revision", "source"} after a successful sync
    cancel: str | None = None  # a running job whose worker is to stop it
    sync_again: uuid.UUID | None = None  # a project pushed to while it synced: the caller syncs it again


def finish(session, job: m.Job, status: str, *, rc: int | None = None, ee_digest: str | None = None,
           scope: list | None = None, error: str | None = None, event_count: int | None = None,
           revision: str | None = None, playbooks: list | None = None, submodules: list | None = None,
           source: str | None = None, content: str | None = None, warnings: list | None = None,
           catalog: dict | None = None, synced_branch: str | None = None,
           inventory: dict | None = None) -> Finished:
    """job is locked by the caller and still pending or running."""
    done = Finished()
    job.status, job.rc, job.ee_digest, job.error = status, rc, ee_digest, error
    if status == "canceled":
        job.cancel_requested_at = job.cancel_requested_at or datetime.now(UTC)
    job.scope, job.event_count, job.warnings = scope or [], event_count, warnings or []
    job.finished_at = datetime.now(UTC)
    if job.kind == "inventory_sync":
        _finish_inventory_sync(session, job, inventory)
        return done
    if job.kind != "project_sync":
        return done
    submodules = submodules or []
    job.project_revision, job.project_submodules, job.project_source = revision, submodules, source
    job.project_content_revision = content if revision else None
    if status == "successful" and revision:
        job.project_playbooks = playbooks or []
        job.project_catalog = catalog
    project = session.get(m.Project, job.project_id, with_for_update=True) if job.project_id else None
    ok = status == "successful" and revision is not None
    if project is not None and project.sync_job_id == job.id:
        project.sync_status = status
        project.sync_error = None if ok else (job.error or None)
        if project.webhook_pending:
            project.webhook_pending = False
            done.sync_again = project.id
        if ok:
            project.revision, project.playbooks = revision, playbooks or []
            project.submodules, project.synced_at = submodules, job.finished_at
            project.content_revision = job.project_content_revision
            project.catalog = catalog
            project.synced_branch = synced_branch or project.branch
    # After the project's lock (above): a launch waiting for this sync has committed by now.
    waiting = session.scalars(select(m.Job).where(m.Job.sync_job_id == job.id, m.Job.status == "waiting")
                              .order_by(m.Job.created_at).with_for_update()).all()
    for w in waiting:
        if ok:
            w.project_revision, w.project_submodules, w.status = revision, submodules, "pending"
            w.project_content_revision = job.project_content_revision
            done.released.append(w.id)
        elif status == "canceled":
            w.status, w.finished_at = "canceled", job.finished_at
            w.canceled_by, w.cancel_requested_at = job.canceled_by, job.cancel_requested_at
            w.error = f"the project sync before this job was canceled (job {job.id})"
        else:
            w.status, w.finished_at = "error", job.finished_at
            w.error = f"the project sync before this job ended {status} (job {job.id})"
    if ok and job.project_id is not None:
        done.synced = {"project_id": str(job.project_id), "revision": revision, "source": source or ""}
    return done


MAX_JOB_WARNINGS = 50


def _finish_inventory_sync(session, job: m.Job, inventory: dict | None) -> None:
    """A successful sync's inventory is applied to its source's claims in a savepoint: a result that can't be
    applied fails the sync and changes nothing. The source shows its last sync, as projects do."""
    source = (session.get(m.InventorySource, job.inventory_source_id, with_for_update=True)
              if job.inventory_source_id else None)
    if job.status == "successful":
        if source is None:
            job.status, job.error = "failed", "the inventory source was removed while it synced"
        elif inventory is None:
            job.status, job.error = "failed", "the sync didn't report an inventory"
        else:
            # One sync at a time per inventory: sources may claim the same hosts and groups.
            session.get(m.Inventory, source.inventory_id, with_for_update=True)
            try:
                with session.begin_nested():
                    changes = inventories.apply(session, source, inventory)
            except inventories.SyncError as e:
                job.status, job.error = "failed", f"the inventory can't be used: {e}"[:10000]
            except IntegrityError:
                job.status, job.error = "failed", "the inventory changed while the sync was applied: sync again"
            else:
                job.inventory_changes = {k: v for k, v in vars(changes).items() if k != "warnings"}
                job.warnings = (job.warnings + changes.warnings)[:MAX_JOB_WARNINGS]
    if source is not None and source.sync_job_id == job.id:
        ok = job.status == "successful"
        source.sync_status = job.status
        source.sync_error = None if ok else (job.error or None)
        if ok:
            source.revision, source.synced_at = job.project_revision, job.finished_at


def cancel(session, job: m.Job, username: str) -> Finished:
    """job is locked by the caller and not finished. Waiting and pending jobs are canceled now (a pending
    job on a worker's queue is refused when the worker tries to start it); a canceled sync cancels the jobs
    waiting for it. A running job's worker is told to stop it (after the caller's commit, see publish) and
    reports "canceled"; reap() cancels it if the worker doesn't within CANCEL_GRACE."""
    if job.status == "running":
        if job.cancel_requested_at is None:
            job.cancel_requested_at, job.canceled_by = datetime.now(UTC), username
        done = Finished()
        done.cancel = str(job.id)
        return done
    job.canceled_by = username
    return finish(session, job, "canceled")


def publish(v, keys: queue.Keys, done: Finished) -> None:
    """Announces a successful sync, or tells a worker to cancel its job; the jobs a sync released are
    dispatched by the caller (dispatch.py)."""
    if done.synced is not None:
        queue.announce_sync(v, keys, done.synced)
    if done.cancel is not None:
        queue.request_cancel(v, keys, done.cancel)


def reap(sessions, v, keys: queue.Keys, now: datetime | None = None) -> int:
    """Fails running jobs a grace period past their timeout, and cancels running jobs whose worker didn't
    confirm a cancel: their worker died or lost the API. Several API instances may run this; locked rows
    are skipped."""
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
        unconfirmed = session.scalars(
            select(m.Job).where(m.Job.status == "running", m.Job.cancel_requested_at < now - CANCEL_GRACE)
            .with_for_update(skip_locked=True)).all()
        for job in unconfirmed:
            results.append(finish(session, job, "canceled",
                                  error=f"worker {job.worker} didn't confirm the cancel within "
                                        f"{int(CANCEL_GRACE.total_seconds())} s; its containers may still run"))
            count += 1
        session.commit()
    for done in results:
        publish(v, keys, done)
    return count


class Reaper(threading.Thread):
    def __init__(self, sessions, v, keys: queue.Keys, interval: float = 30.0) -> None:
        super().__init__(name="glodrik-reaper", daemon=True)
        self.sessions, self.v, self.keys, self.interval = sessions, v, keys, interval
        self.stopping = threading.Event()

    def run(self) -> None:
        while not self.stopping.is_set():
            try:
                if n := reap(self.sessions, self.v, self.keys):
                    log.warning("ended %d jobs past their timeout or cancel", n)
            except Exception:  # noqa: BLE001 - keep the thread alive, retry
                log.exception("reaper failed, retrying")
            self.stopping.wait(self.interval)

    def stop(self) -> None:
        self.stopping.set()
