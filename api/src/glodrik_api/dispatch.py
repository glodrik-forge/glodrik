"""Dispatching jobs to workers (docs: design/workers.md).

A pending job without a worker, or whose worker is no longer online, gets the eligible worker with the
fewest running and assigned jobs, and goes on that worker's queue (<prefix>:worker:<name>):

- a sync: a worker taking syncs; the one that synced the project last if it can;
- a playbook job of a git project: a worker taking playbooks that has the job's commit, because it ran
  the sync that fetched it or its copy from that sync's source is as of a time after the sync finished;
- a playbook job of a local project: any worker taking playbooks.

Without an eligible worker, the job keeps waiting with a reason. dispatch() runs right after launches,
finished syncs and copy reports, and every few seconds in a thread; several API instances may run it,
locked jobs are skipped.
"""

from __future__ import annotations

import logging
import threading
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select

from . import models as m
from . import queue

log = logging.getLogger("glodrik.dispatch")

SYNCS, PLAYBOOKS = ("all", "syncs"), ("all", "playbooks")


def live_workers(session, offline_seconds: float, now: datetime) -> list[m.Worker]:
    """Workers that may get jobs: online state and a recent heartbeat."""
    since = now - timedelta(seconds=offline_seconds)
    return list(session.scalars(select(m.Worker).where(m.Worker.state == "online", m.Worker.last_seen_at >= since)
                                .order_by(m.Worker.name)))


def has_commit(session, worker: m.Worker, project_id, revision: str, cache: dict) -> bool:
    """The worker ran a sync that fetched the commit, or copied the project from that sync's source after it."""
    key = (project_id, revision)
    if key not in cache:
        cache[key] = session.execute(
            select(m.Job.worker, m.Job.project_source, m.Job.finished_at)
            .where(m.Job.kind == "project_sync", m.Job.project_id == project_id, m.Job.project_revision == revision,
                   m.Job.status == "successful")).all()
    syncs = cache[key]
    if any(w == worker.name for w, _, _ in syncs):
        return True
    copy = session.get(m.WorkerCopy, (worker.id, project_id))
    if copy is None or copy.as_of is None or copy.status in ("failed", "missing"):
        return False
    return any(source and source == copy.source and finished is not None and finished <= copy.as_of
               for _, source, finished in syncs)


def dispatch(sessions, v, keys: queue.Keys, offline_seconds: float, now: datetime | None = None) -> int:
    """Assigns what it can; returns how many jobs it assigned."""
    now = now or datetime.now(UTC)
    assigned: list[tuple[str, str]] = []
    with sessions() as session:
        live = live_workers(session, offline_seconds, now)
        names = [w.name for w in live]
        stale = or_(m.Job.assigned_worker.is_(None), m.Job.assigned_worker.not_in(names) if names else True)
        jobs = session.scalars(select(m.Job).where(m.Job.status == "pending", stale)
                               .order_by(m.Job.created_at).limit(200).with_for_update(skip_locked=True)).all()
        if not jobs:
            return 0
        load: dict[str, int] = defaultdict(int)
        for name, count in session.execute(
                select(m.Job.assigned_worker, func.count()).where(m.Job.status.in_(("pending", "running")),
                                                                  m.Job.assigned_worker.in_(names))
                .group_by(m.Job.assigned_worker)):
            load[name] = count
        cache: dict = {}
        last_sync_worker: dict = {}
        for job in jobs:
            if job.kind == "project_sync":
                candidates = [w for w in live if w.role in SYNCS]
                reason = "no online worker takes syncs"
                if job.project_id not in last_sync_worker:
                    last_sync_worker[job.project_id] = session.scalars(
                        select(m.Job.worker).where(m.Job.kind == "project_sync", m.Job.project_id == job.project_id,
                                                   m.Job.status == "successful")
                        .order_by(m.Job.finished_at.desc()).limit(1)).first()
                preferred = [w for w in candidates if w.name == last_sync_worker[job.project_id]]
                candidates = preferred or candidates
            else:
                candidates = [w for w in live if w.role in PLAYBOOKS]
                reason = "no online worker takes playbooks"
                if candidates and job.project_revision is not None:
                    candidates = [w for w in candidates
                                  if has_commit(session, w, job.project_id, job.project_revision, cache)]
                    reason = f"no online worker has commit {job.project_revision[:12]} of the project yet"
            if not candidates:
                job.pending_reason = reason
                continue
            worker = min(candidates, key=lambda w: (load[w.name], w.name))
            load[worker.name] += 1
            job.assigned_worker, job.assigned_at, job.pending_reason = worker.name, now, None
            assigned.append((worker.name, str(job.id)))
        session.commit()
    for name, job_id in assigned:
        queue.assign(v, keys, name, job_id)
    return len(assigned)


class Dispatcher(threading.Thread):
    """dispatch() every few seconds, and at once after wake()."""

    def __init__(self, sessions, v, keys: queue.Keys, offline_seconds: float, interval: float = 3.0) -> None:
        super().__init__(name="glodrik-dispatcher", daemon=True)
        self.sessions, self.v, self.keys = sessions, v, keys
        self.offline_seconds, self.interval = offline_seconds, interval
        self.stopping, self.woken = threading.Event(), threading.Event()

    def run(self) -> None:
        while not self.stopping.is_set():
            self.woken.clear()
            try:
                dispatch(self.sessions, self.v, self.keys, self.offline_seconds)
            except Exception:  # noqa: BLE001 - keep the thread alive, retry
                log.exception("dispatch failed, retrying")
            self.woken.wait(self.interval)

    def wake(self) -> None:
        self.woken.set()

    def stop(self) -> None:
        self.stopping.set()
        self.woken.set()
