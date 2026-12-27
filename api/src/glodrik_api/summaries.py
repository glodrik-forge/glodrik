# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Job summaries and output retention.

Stored events already hold everything statistics need: per host and task the
result, the module (resolved_action), start, end and duration. Three things
happen here:

1. derive(): when an event is stored, its result and timing go into columns of
   job_events, so filters and the stats views don't have to dig through JSON.
2. summarize(): once a job is finished and its events are stored, it gets
   summaries per host, per task and per module. They're small and kept for
   years, so statistics don't depend on the raw events.
3. delete_expired_output(): raw events of jobs finished longer ago than the
   retention period are deleted. Summaries stay.

A Maintenance thread per API instance runs 2 and 3. Rows are locked with
SKIP LOCKED, so several instances never work on the same job.
"""

from __future__ import annotations

import logging
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, text

from . import auth
from . import models as m

log = logging.getLogger("glodrik.summaries")

FINISHED = ("successful", "failed", "error", "canceled")
# A finished job whose events don't all arrive (a worker lost some) is
# summarized anyway after this long.
LATE_EVENTS = timedelta(minutes=2)
PROJECT_PREFIX = "/runner/project/"

# Final results per host and task. runner_item_on_* are results of single loop
# items; the task's own runner_on_* result covers them.
RESULT_EVENTS = {
    "runner_on_ok",
    "runner_on_failed",
    "runner_on_unreachable",
    "runner_on_skipped",
    "runner_on_async_ok",
    "runner_on_async_failed",
}
ITEM_EVENTS = {"runner_item_on_ok", "runner_item_on_failed", "runner_item_on_skipped"}
STATUSES = ("ok", "changed", "failed", "ignored", "unreachable", "skipped")


def _time(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        t = datetime.fromisoformat(value)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def result_status(event: str, data: dict) -> str | None:
    if event not in RESULT_EVENTS and event not in ITEM_EVENTS:
        return None
    if event.endswith("_ok"):
        res = data.get("res")
        return "changed" if isinstance(res, dict) and res.get("changed") is True else "ok"
    if event.endswith("_failed"):
        return "ignored" if data.get("ignore_errors") is True else "failed"
    if event.endswith("_unreachable"):
        return "unreachable"
    return "skipped"


def derive(ev: dict) -> dict:
    """Columns of job_events taken from an ansible-runner event."""
    event = str(ev.get("event", ""))
    data = ev.get("event_data") or {}
    duration = data.get("duration")
    return {
        "status": result_status(event, data),
        "task_uuid": str(data["task_uuid"])[:64] if data.get("task_uuid") else None,
        "action": str(data.get("resolved_action") or data.get("task_action") or "")[:255] or None,
        "started": _time(data.get("start")),
        "ended": _time(data.get("end")),
        "duration": float(duration) if isinstance(duration, (int, float)) else None,
    }


def task_path(path: str | None) -> str | None:
    return path.removeprefix(PROJECT_PREFIX) if path else path


# --- computing summaries -----------------------------------------------------------


@dataclass
class Counts:
    ok: int = 0
    changed: int = 0
    failed: int = 0
    ignored: int = 0
    unreachable: int = 0
    skipped: int = 0

    def add(self, status: str) -> None:
        if status in ("ok", "changed"):
            self.ok += 1  # as in PLAY RECAP, ok includes changed
        if status != "ok":
            setattr(self, status, getattr(self, status) + 1)


@dataclass
class HostSummary(Counts):
    rescued: int = 0
    started_at: datetime | None = None
    finished_at: datetime | None = None

    @property
    def duration(self) -> float | None:
        if self.started_at and self.finished_at:
            return (self.finished_at - self.started_at).total_seconds()
        return None


@dataclass
class TaskStat(Counts):
    play: str | None = None
    task: str | None = None
    task_path: str | None = None
    action: str | None = None
    hosts: set = field(default_factory=set)
    duration_total: float = 0.0
    duration_max: float = 0.0
    started_at: datetime | None = None
    finished_at: datetime | None = None


@dataclass
class ModuleStat(Counts):
    count: int = 0
    duration_total: float = 0.0


@dataclass
class Summary:
    hosts: dict[str, HostSummary]
    tasks: list[TaskStat]
    modules: dict[str, ModuleStat]


def _earlier(a, b):
    return b if a is None or (b is not None and b < a) else a


def _later(a, b):
    return b if a is None or (b is not None and b > a) else a


RESULT_SQL = text("""
    SELECT event, host, status, action, started, ended, duration,
           data->'event_data'->>'task' AS task,
           data->'event_data'->>'task_path' AS task_path,
           data->'event_data'->>'play' AS play
    FROM job_events
    WHERE job_id = :job_id AND status IS NOT NULL AND event = ANY(:events)
    ORDER BY counter
""")
RECAP_SQL = text("""
    SELECT data->'event_data' FROM job_events
    WHERE job_id = :job_id AND event = 'playbook_on_stats' ORDER BY counter DESC LIMIT 1
""")
# ansible's names in playbook_on_stats -> ours
RECAP_FIELDS = {
    "ok": "ok",
    "changed": "changed",
    "failures": "failed",
    "ignored": "ignored",
    "dark": "unreachable",
    "skipped": "skipped",
    "rescued": "rescued",
}


def compute(session, job_id) -> Summary:
    """Summaries from the job's stored events. Works for running jobs too."""
    hosts: dict[str, HostSummary] = defaultdict(HostSummary)
    tasks: dict[tuple, TaskStat] = {}
    modules: dict[str, ModuleStat] = defaultdict(ModuleStat)
    rows = session.execute(RESULT_SQL, {"job_id": job_id, "events": sorted(RESULT_EVENTS)})
    for r in rows:
        if r.host:
            h = hosts[r.host]
            h.add(r.status)
            h.started_at, h.finished_at = _earlier(h.started_at, r.started), _later(h.finished_at, r.ended)
        path = task_path(r.task_path)
        key = (r.play, path, r.task, r.action)
        t = tasks.get(key)
        if t is None:
            t = tasks[key] = TaskStat(play=r.play, task=r.task, task_path=path, action=r.action)
        t.add(r.status)
        if r.host:
            t.hosts.add(r.host)
        t.duration_total += r.duration or 0.0
        t.duration_max = max(t.duration_max, r.duration or 0.0)
        t.started_at, t.finished_at = _earlier(t.started_at, r.started), _later(t.finished_at, r.ended)
        if r.action:
            mod = modules[r.action]
            mod.add(r.status)
            mod.count += 1
            mod.duration_total += r.duration or 0.0

    # The recap is what the output shows, and the only source for "rescued".
    recap = session.execute(RECAP_SQL, {"job_id": job_id}).scalar()
    if isinstance(recap, dict):
        for theirs, ours in RECAP_FIELDS.items():
            per_host = recap.get(theirs)
            if not isinstance(per_host, dict):
                continue
            for host, n in per_host.items():
                if isinstance(n, int):
                    setattr(hosts[host], ours, n)
        for host in recap.get("processed") or {}:
            hosts[host]  # noqa: B018 - a host without results still gets a row

    return Summary(hosts=dict(hosts), tasks=list(tasks.values()), modules=dict(modules))


def _counts(c: Counts) -> dict:
    return {s: getattr(c, s) for s in STATUSES}


def write(session, job: m.Job, summary: Summary) -> None:
    for model in (m.JobHostSummary, m.JobTaskStat, m.JobModuleStat):
        session.execute(delete(model).where(model.job_id == job.id))
    session.add_all(
        m.JobHostSummary(
            job_id=job.id,
            host=host[:253],
            **_counts(h),
            rescued=h.rescued,
            started_at=h.started_at,
            finished_at=h.finished_at,
            duration=h.duration,
        )
        for host, h in summary.hosts.items()
    )
    session.add_all(
        m.JobTaskStat(
            job_id=job.id,
            play=t.play,
            task=t.task,
            task_path=t.task_path,
            action=t.action,
            **_counts(t),
            hosts=len(t.hosts),
            duration_total=t.duration_total,
            duration_max=t.duration_max,
            started_at=t.started_at,
            finished_at=t.finished_at,
        )
        for t in summary.tasks
    )
    session.add_all(
        m.JobModuleStat(job_id=job.id, action=action, **_counts(s), count=s.count, duration_total=s.duration_total)
        for action, s in summary.modules.items()
    )
    job.summarized_at = datetime.now(UTC)


def summarize(session, job: m.Job) -> None:
    write(session, job, compute(session, job.id))


# --- background work ---------------------------------------------------------------


def summarize_pending(sessions, limit: int = 20) -> int:
    """Summarizes finished jobs whose events are all stored (or overdue)."""
    stored = (
        select(func.count())
        .select_from(m.JobEvent)
        .where(m.JobEvent.job_id == m.Job.id)
        .correlate(m.Job)
        .scalar_subquery()
    )
    done = 0
    with sessions() as session:
        jobs = session.scalars(
            select(m.Job)
            .where(
                m.Job.status.in_(FINISHED),
                m.Job.summarized_at.is_(None),
                (stored >= func.coalesce(m.Job.event_count, 0)) | (m.Job.finished_at < datetime.now(UTC) - LATE_EVENTS),
            )
            .order_by(m.Job.finished_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).all()
        for job in jobs:
            summarize(session, job)
            done += 1
        session.commit()
    return done


def delete_expired_output(sessions, retention_days: int, limit: int = 50) -> int:
    """Deletes the events of summarized jobs that finished before the retention period."""
    if retention_days <= 0:
        return 0
    cutoff = datetime.now(UTC) - timedelta(days=retention_days)
    with sessions() as session:
        jobs = session.scalars(
            select(m.Job)
            .where(m.Job.finished_at < cutoff, m.Job.summarized_at.is_not(None), m.Job.output_deleted_at.is_(None))
            .order_by(m.Job.finished_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).all()
        for job in jobs:
            session.execute(delete(m.JobEvent).where(m.JobEvent.job_id == job.id))
            job.output_deleted_at = datetime.now(UTC)
        session.commit()
        return len(jobs)


class Maintenance(threading.Thread):
    def __init__(self, sessions, retention_days: int, interval: float = 5.0, settings=None) -> None:
        super().__init__(name="glodrik-maintenance", daemon=True)
        self.sessions, self.retention_days, self.interval = sessions, retention_days, interval
        self.settings = settings  # failed Library imports go with their output, files too (library_jobs.py)
        self.stopping = threading.Event()

    def run(self) -> None:
        last_retention = 0.0
        while not self.stopping.is_set():
            try:
                while summarize_pending(self.sessions) and not self.stopping.is_set():
                    pass
                now = datetime.now(UTC).timestamp()
                if now - last_retention > 3600:
                    while delete_expired_output(self.sessions, self.retention_days) and not self.stopping.is_set():
                        pass
                    with self.sessions() as db:
                        auth.delete_expired_sessions(db)
                    from .library_jobs import delete_failed

                    delete_failed(self.sessions, self.retention_days, self.settings)
                    if self.settings is not None:
                        from .project_archives import prune_all

                        prune_all(self.sessions, self.settings)
                    last_retention = now
            except Exception:  # noqa: BLE001 - keep the thread alive, retry
                log.exception("maintenance failed, retrying")
            self.stopping.wait(self.interval)

    def stop(self) -> None:
        self.stopping.set()
