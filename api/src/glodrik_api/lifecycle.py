# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finishing jobs: what a worker reports (POST /api/internal/jobs/{id}/finish) and what the API decides
for jobs whose worker went quiet (timeouts).

finish() changes the job, and for a sync its project or inventory source and the jobs waiting for it, in
the caller's transaction; publish() does what has to wait for the commit: announcing a successful sync, so
workers copy the project's clone. Jobs released from waiting, and inventory syncs a project sync started,
are dispatched afterwards (dispatch.py).

A launch waits for its project sync (Job.sync_job_id) and its inventory syncs (job_inventory_syncs):
it goes on the queue when the last of them succeeds,
and fails with the first that doesn't. An inventory source's sync waits for the project's sync of the source's own
branch the same way. Lock order: the sync's job, its project, the project's sources (or
the sync's source and its inventory), then the waiting jobs.
"""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from . import environments, facts, inventories, library_jobs, queue, telemetry
from . import models as m

log = logging.getLogger("glodrik.lifecycle")

GRACE = timedelta(seconds=60)  # past a job's timeout before the API gives up on its worker
CANCEL_GRACE = timedelta(seconds=60)  # after a cancel request before the API cancels without the worker


@dataclass
class Finished:
    released: list[uuid.UUID] = field(default_factory=list)  # waiting jobs now pending, new inventory syncs
    synced: dict | None = None  # {"project_id", "revision", "source"} after a successful sync
    cancel: str | None = None  # a running job whose worker is to stop it
    sync_again: uuid.UUID | None = None  # a project pushed to while it synced: the caller syncs it again
    files: list[str] = field(default_factory=list)  # Library files nothing holds any more: removed after the commit


def finish(
    session,
    job: m.Job,
    status: str,
    *,
    rc: int | None = None,
    ee_digest: str | None = None,
    scope: list | None = None,
    error: str | None = None,
    event_count: int | None = None,
    revision: str | None = None,
    playbooks: list | None = None,
    submodules: list | None = None,
    source: str | None = None,
    content: str | None = None,
    warnings: list | None = None,
    catalog: dict | None = None,
    synced_branch: str | None = None,
    inventory: dict | None = None,
    inventory_partial: bool = False,
    library: dict | None = None,
    reported_facts: dict | None = None,
    settings=None,
) -> Finished:
    """job is locked by the caller and still pending or running. reported_facts: a playbook job's facts that its
    hosts gathered or changed, stored if it uses the fact cache (facts.store)."""
    done = Finished()
    job.status, job.rc, job.ee_digest, job.error = status, rc, ee_digest, error
    job.asked_secrets = None  # only for its run
    if status == "canceled":
        job.cancel_requested_at = job.cancel_requested_at or datetime.now(UTC)
    job.scope, job.event_count = scope or [], event_count
    job.step = job.step_started_at = None
    # A Library sync's versions came while it ran (library_jobs.file_synced), with their warnings: those stay.
    if job.kind == "library_sync":
        job.warnings = list(dict.fromkeys([*(job.warnings or []), *(warnings or [])]))[:50]
    else:
        job.warnings = warnings or []
    job.finished_at = datetime.now(UTC)
    telemetry.JOBS_FINISHED.add(1, {"kind": job.kind, "status": status})
    if job.trigger == "cli":  # a test run's working copy isn't kept (its hash and size are, testruns.py)
        session.execute(delete(m.JobUpload).where(m.JobUpload.job_id == job.id))
    environments.ran_digest(session, job, ee_digest)  # another digest than the inspected one: inspected again
    if job.kind == "inventory_sync":
        _finish_inventory_sync(session, job, inventory, inventory_partial, done)
        return done
    if job.kind == "library_import":
        library_jobs.finish_import(session, job, library)
        return done
    if job.kind == "library_sync":
        done.files = library_jobs.finish_sync(session, settings, job, library)
        return done
    if job.kind == "playbook" and reported_facts:
        job.warnings = [*job.warnings, *facts.store(session, job, reported_facts)][:50]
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
            new_commit = revision != project.revision
            project.revision, project.playbooks = revision, playbooks or []
            project.submodules, project.synced_at = submodules, job.finished_at
            project.content_revision = job.project_content_revision
            project.catalog = catalog
            project.synced_branch = synced_branch or project.branch
            if new_commit:
                _sync_sources_after(session, project, job, done)
    # After the project's lock (above): a launch waiting for this sync has committed by now.
    waiting = session.scalars(
        select(m.Job)
        .where(m.Job.sync_job_id == job.id, m.Job.status == "waiting")
        .order_by(m.Job.created_at)
        .with_for_update()
    ).all()
    for w in waiting:
        if ok:
            w.project_revision, w.project_submodules = revision, submodules
            w.project_content_revision = job.project_content_revision
        _settle(session, w, job, ok, "the project sync", done)
        if w.kind == "inventory_sync" and not ok:  # a source's branch: the source and its launches learn it
            _finish_inventory_sync(session, w, None, False, done)
    if ok and job.project_id is not None:
        done.synced = {"project_id": str(job.project_id), "revision": revision, "source": source or ""}
    return done


MAX_JOB_WARNINGS = 50


def _settle(session, w: m.Job, sync: m.Job, ok: bool, what: str, done: Finished, reason: bool = False) -> None:
    """w, a waiting job (locked), after one of its syncs finished: pending once all of them succeeded (the
    others are read after w's lock, so two syncs finishing together don't both leave it waiting), canceled
    or failed with the first that didn't. reason: with the sync's error, for those who can't see the sync."""
    if not ok:
        w.asked_secrets = None
        why = f": {sync.error}" if reason and sync.error else ""
        if sync.status == "canceled":
            w.status, w.finished_at = "canceled", sync.finished_at
            w.canceled_by, w.cancel_requested_at = sync.canceled_by, sync.cancel_requested_at
            w.error = f"{what} before this job was canceled (job {sync.id})"
        else:
            w.status, w.finished_at = "error", sync.finished_at
            w.error = f"{what} before this job ended {sync.status} (job {sync.id}){why}"[:10000]
        return
    others = [
        i
        for i in session.scalars(
            select(m.job_inventory_syncs.c.sync_job_id).where(m.job_inventory_syncs.c.job_id == w.id)
        )
    ]
    if w.sync_job_id is not None:
        others.append(w.sync_job_id)
    others = [i for i in others if i != sync.id]
    if others and session.scalar(
        select(func.count()).select_from(m.Job).where(m.Job.id.in_(others), m.Job.status != "successful")
    ):
        return
    w.status = "pending"
    done.released.append(w.id)


def inventory_sync_job(
    session,
    src: m.InventorySource,
    user: m.User | None,
    launched_by: str | None = None,
    trigger: str = "manual",
    launched_by_id: uuid.UUID | None = None,
) -> m.Job:
    """A pending sync of the source, not queued yet: it reads the project's last synced commit (a local
    project: its directory; the caller refuses a git project that was never synced). The source's row is
    locked by the caller."""
    project = session.get(m.Project, src.project_id) if src.project_id else None
    inv = session.get(m.Inventory, src.inventory_id)
    revision, submodules, content, branch = None, [], None, None
    if project is not None and project.kind == "git":
        revision, submodules, content = project.revision, project.submodules, project.content_revision
        branch = project.synced_branch or project.branch
    job = m.Job(
        id=uuid.uuid4(),
        kind="inventory_sync",
        inventory_source_id=src.id,
        inventory_id=inv.id,
        project_id=src.project_id,
        project_revision=revision,
        project_branch=branch,
        project_submodules=list(submodules),
        project_content_revision=content,
        template_name=f"{inv.name} / {src.name}"[:127],
        organization_id=inv.organization_id,
        team_id=inv.team_id,
        timeout_seconds=src.timeout_seconds,
        limit=src.limit or None,
        verbosity=src.verbosity,
        ee_image=src.execution_environment.image if src.execution_environment else None,
        execution_environment_id=src.execution_environment_id,
        launched_by_id=user.id if user else launched_by_id,
        launched_by=user.username if user else launched_by,
        trigger=trigger,
    )
    session.add(job)
    session.flush()
    src.sync_job_id, src.sync_status, src.sync_again = job.id, "pending", False
    return job


def _sync_sources_after(session, project: m.Project, sync: m.Job, done: Finished) -> None:
    """The project's sync brought a new commit: its sources with sync after the project sync now, or once
    their running sync ends (sync_again)."""
    sources = session.scalars(
        select(m.InventorySource)
        .where(m.InventorySource.project_id == project.id, m.InventorySource.sync_after_project)
        .order_by(m.InventorySource.id)
        .with_for_update()
    ).all()
    for src in sources:
        if src.sync_status in ("pending", "running") and src.sync_job_id is not None:
            src.sync_again = True
        else:
            job = inventory_sync_job(
                session, src, None, launched_by=sync.launched_by, trigger="project", launched_by_id=sync.launched_by_id
            )
            done.released.append(job.id)


def _finish_inventory_sync(session, job: m.Job, inventory: dict | None, partial: bool, done: Finished) -> None:
    """A successful sync's inventory is applied to its source's claims in a savepoint: a result that can't be
    applied fails the sync and changes nothing. The source shows its last sync, as projects do, and the
    launches waiting for the sync go on (or fail)."""
    source = (
        session.get(m.InventorySource, job.inventory_source_id, with_for_update=True)
        if job.inventory_source_id
        else None
    )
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
                    changes = inventories.apply(session, source, inventory, keep=partial and source.keep_if_unread)
            except inventories.SyncError as e:
                job.status, job.error = "failed", f"the inventory can't be used: {e}"[:10000]
            except IntegrityError:
                job.status, job.error = "failed", "the inventory changed while the sync was applied: sync again"
            else:
                job.inventory_changes = {k: v for k, v in vars(changes).items() if k != "warnings"}
                job.warnings = (job.warnings + changes.warnings)[:MAX_JOB_WARNINGS]
    ok = job.status == "successful"
    if source is not None and source.sync_job_id == job.id:
        source.sync_status = job.status
        source.sync_error = None if ok else (job.error or None)
        if ok:
            source.revision, source.synced_at = job.project_revision, job.finished_at
        if source.sync_again:
            again = inventory_sync_job(
                session, source, None, launched_by=job.launched_by, trigger="project", launched_by_id=job.launched_by_id
            )
            done.released.append(again.id)
    # After the source's lock (above): a launch waiting for this sync has committed by now.
    waiting = session.scalars(
        select(m.Job)
        .join(m.job_inventory_syncs, m.job_inventory_syncs.c.job_id == m.Job.id)
        .where(m.job_inventory_syncs.c.sync_job_id == job.id, m.Job.status == "waiting")
        .order_by(m.Job.created_at)
        .with_for_update(of=m.Job)
    ).all()
    name = source.name if source is not None else job.template_name
    for w in waiting:
        _settle(session, w, job, ok, f"the sync of inventory source {name}", done, reason=True)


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
            select(m.Job)
            .where(m.Job.status == "running", m.Job.timeout_seconds > 0, m.Job.started_at + timeout < now - GRACE)
            .with_for_update(skip_locked=True)
        ).all()
        results = []
        for job in overdue:
            results.append(
                finish(
                    session,
                    job,
                    "error",
                    error=f"timed out: no result from worker {job.worker} within {job.timeout_seconds} s",
                )
            )
            count += 1
        unconfirmed = session.scalars(
            select(m.Job)
            .where(m.Job.status == "running", m.Job.cancel_requested_at < now - CANCEL_GRACE)
            .with_for_update(skip_locked=True)
        ).all()
        for job in unconfirmed:
            results.append(
                finish(
                    session,
                    job,
                    "canceled",
                    error=f"worker {job.worker} didn't confirm the cancel within "
                    f"{int(CANCEL_GRACE.total_seconds())} s; its containers may still run",
                )
            )
            count += 1
        from .testruns import UPLOAD_WAIT

        never = session.scalars(
            select(m.Job)
            .where(m.Job.trigger == "cli", m.Job.status == "waiting", m.Job.created_at < now - UPLOAD_WAIT)
            .with_for_update(skip_locked=True)
        ).all()
        for job in never:  # a test run whose CLI never sent the working copy
            results.append(finish(session, job, "error", error="the working copy never came from the CLI"))
            count += 1
        from .external import STALE, stale_error

        stale = session.scalars(
            select(m.Job)
            .where(m.Job.kind == "external", m.Job.status == "running", m.Job.reported_at < now - STALE)
            .with_for_update(skip_locked=True)
        ).all()
        for job in stale:  # an external run whose controller went quiet (external.py)
            results.append(finish(session, job, "error", error=stale_error(job)))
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
