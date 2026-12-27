# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dispatching jobs to workers.

A pending job without a worker, or whose worker is no longer online, gets the eligible worker with the
fewest running and assigned jobs for how many it runs at a time, and goes on that worker's queue
(<prefix>:worker:<name>):

- a sync: a worker taking syncs; the one that synced the project last if it can;
- a playbook job of a git project: a worker taking playbooks that has the job's commit, because it ran
  the sync that fetched it or its copy from that sync's source is as of a time after the sync finished;
  any, once the commit's archive is in the API (project_archives.py). Of equally loaded ones, one that has it;
- a playbook job of a local project: any worker taking playbooks.

A template's jobs run one after another unless it allows simultaneous ones: a job waits, without a worker, until no
other job of its template is assigned or running.

Playbook jobs prefer workers whose latest checks reach the gateways their inventory uses (gateway_checks.py); if
none does, they still get one: their limit may not need that gateway, and the worker checks the gateways the job's
hosts use when it starts.

Workers in a zone take only the jobs of that zone (zones.py: the zone of the hosts in the job's limit, or of the
synced source), the others only those of the main zone. A job whose hosts are in several zones ends with an error.
A job in a zone waits until its commit's archive is in the API (project_archives.py).

The job that updates a machine never runs on the machine's own worker (Job.excluded_worker, updates.py).

Only workers of a version that works with the API's get work (versions.py: COMPATIBLE_FROM or newer). During a
rolling update, workers of the previous release keep getting jobs; older ones get none until they're updated (jobs
already running on them finish there).

Without an eligible worker, the job keeps waiting with a reason; every run looks at all waiting jobs, in
batches, so jobs no worker can take don't hold up newer ones. dispatch() runs right after launches,
finished syncs and copy reports, and every few seconds in a thread; several API instances may run it,
locked jobs are skipped.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, case, func, or_, select, true, tuple_

from . import commands, gateway_checks, lifecycle, project_archives, queue, topology, versions, zones
from . import models as m

log = logging.getLogger("glodrik.dispatch")

SYNCS, PLAYBOOKS = ("all", "syncs"), ("all", "playbooks")


def live_workers(session, offline_seconds: float, now: datetime) -> list[m.Worker]:
    """Workers that may get jobs: online state and a recent heartbeat."""
    since = now - timedelta(seconds=offline_seconds)
    return list(
        session.scalars(
            select(m.Worker).where(m.Worker.state == "online", m.Worker.last_seen_at >= since).order_by(m.Worker.name)
        )
    )


def has_commit(session, worker: m.Worker, project_id, revision: str, cache: dict) -> bool:
    """The worker ran a sync that fetched the commit, or copied the project from that sync's source after it.
    cache: per dispatch run, so a backlog of jobs for the same commit costs a few queries."""
    key = (project_id, revision)
    if key not in cache:
        cache[key] = session.execute(
            select(m.Job.worker, m.Job.project_source, m.Job.finished_at).where(
                m.Job.kind == "project_sync",
                m.Job.project_id == project_id,
                m.Job.project_revision == revision,
                m.Job.status == "successful",
            )
        ).all()
    syncs = cache[key]
    if any(w == worker.name for w, _, _ in syncs):
        return True
    copy_key = ("copy", worker.id, project_id)
    if copy_key not in cache:
        cache[copy_key] = session.get(m.WorkerCopy, (worker.id, project_id))
    copy = cache[copy_key]
    if copy is None or copy.as_of is None or copy.status in ("failed", "missing"):
        return False
    return any(
        source and source == copy.source and finished is not None and finished <= copy.as_of
        for _, source, finished in syncs
    )


def _other_version(others: list[m.Worker], roles: tuple[str, ...], what: str) -> str | None:
    """Why no worker takes it, if only workers of a version too old for this API's would."""
    found = sorted({w.version or "unknown" for w in others if w.role in roles})
    if not found:
        return None
    return (
        f"the online workers that take {what} run a version ({', '.join(found)}) older than Glodrik "
        f"{versions.COMPATIBLE_FROM}, which this Glodrik {topology.version()} needs"
    )


# Pending jobs per batch: each batch is locked, assigned and committed on its own, so locks stay short.
BATCH = 200


def dispatch(
    sessions, v, keys: queue.Keys, offline_seconds: float, now: datetime | None = None, no_worker_seconds: float = 0
) -> int:
    """Assigns what it can; returns how many jobs it assigned. Every pending job without a live worker is looked
    at, oldest first, in batches: jobs no worker can take (yet) keep their reason and don't hold up newer ones.
    With no_worker_seconds, a job no worker could take for that long ends with an error saying why (the app's
    dispatcher thread passes GLODRIK_NO_WORKER_TIMEOUT_SECONDS; dispatches right after a request don't end jobs)."""
    now = now or datetime.now(UTC)
    total = 0
    limit = timedelta(seconds=no_worker_seconds) if no_worker_seconds > 0 else None
    with sessions() as session:
        live = live_workers(session, offline_seconds, now)
        names = [w.name for w in live if topology.current(w)]  # a job waiting for a too old worker gets another
        stale = or_(m.Job.assigned_worker.is_(None), m.Job.assigned_worker.not_in(names) if names else true())
        load: dict[str, int] = defaultdict(int)
        for name, count in session.execute(
            select(m.Job.assigned_worker, func.count())
            .where(m.Job.status.in_(("pending", "running")), m.Job.assigned_worker.in_(names))
            .group_by(m.Job.assigned_worker)
        ):
            load[name] = count
        cache: dict = {}
        last_sync_worker: dict = {}
        after: tuple[datetime, object] | None = None
        while True:
            query = select(m.Job).where(
                m.Job.status == "pending", stale, or_(m.Job.held_until.is_(None), m.Job.held_until <= now)
            )
            if after is not None:
                query = query.where(tuple_(m.Job.created_at, m.Job.id) > after)
            jobs = session.scalars(
                query.order_by(m.Job.created_at, m.Job.id).limit(BATCH).with_for_update(skip_locked=True)
            ).all()
            if not jobs:
                break
            after = (jobs[-1].created_at, jobs[-1].id)
            assigned, ended = _assign(session, jobs, live, load, cache, last_sync_worker, now)
            ended += [
                _end(session, job, now, limit)
                for job in jobs
                if job.status == "pending"
                and limit
                and job.assigned_worker not in names
                and job.no_worker_since is not None
                and now - job.no_worker_since >= limit
            ]
            kinds = {
                str(id): kind
                for id, kind in session.execute(select(m.Job.id, QUEUE_KIND).where(m.Job.id.in_([j.id for j in jobs])))
            }
            session.commit()
            for name, job_id in assigned:
                queue.assign(v, keys, name, job_id, kinds[str(job_id)])
            for done in ended:
                lifecycle.publish(v, keys, done)
            total += len(assigned)
            if len(jobs) < BATCH:
                break
    return total


# A job's kind on its worker's queue. An update of a Glodrik machine (updates.py) has a slot of its own there: it can't
# wait for the jobs of a worker that is to be updated next.
QUEUE_KIND = case(
    (
        select(m.Template.id)
        .where(m.Template.id == m.Job.template_id, m.Template.built_in == commands.UPDATE)
        .exists(),
        "update",
    ),
    else_=m.Job.kind,
)


def _assign(
    session,
    jobs: list[m.Job],
    live: list[m.Worker],
    load: dict[str, int],
    cache: dict,
    last_sync_worker: dict,
    now: datetime,
) -> tuple[list[tuple[str, str]], list[lifecycle.Finished]]:
    """Assigns the jobs of one batch to the least loaded eligible worker; the others get their reason. A job whose
    hosts are in several worker zones ends with an error."""
    current = [w for w in live if topology.current(w)]
    assigned: list[tuple[str, str]] = []
    ended: list[lifecycle.Finished] = []
    templates: dict[uuid.UUID, str] = {}  # per batch: its locks go with its commit
    for job in jobs:
        try:
            job.zone_id = _zone(session, job, cache)
        except (zones.MixedZones, zones.LimitError) as e:
            ended.append(lifecycle.finish(session, job, "error", error=f"can't start: {e}"))
            continue
        usable = [w for w in current if w.zone_id == job.zone_id and w.name != job.excluded_worker]
        others = [w for w in live if not topology.current(w) and w.zone_id == job.zone_id]
        having: set[str] = set()  # the workers with the job's commit in their clone
        if job.kind == "playbook" and job.template_id is not None:
            if job.template_id not in templates:
                templates[job.template_id] = _template_state(session, job.template_id, live)
            if templates[job.template_id] == "locked":
                continue
            if templates[job.template_id] == "busy":
                job.pending_reason, job.no_worker_since = TEMPLATE_BUSY, None
                continue
        if job.kind == "project_sync":
            roles, what = SYNCS, "syncs"
            candidates = [w for w in usable if w.role in SYNCS]
            reason = "no online worker takes syncs"
            if job.project_id not in last_sync_worker:
                last_sync_worker[job.project_id] = session.scalars(
                    select(m.Job.worker)
                    .where(
                        m.Job.kind == "project_sync", m.Job.project_id == job.project_id, m.Job.status == "successful"
                    )
                    .order_by(m.Job.finished_at.desc())
                    .limit(1)
                ).first()
            preferred = [w for w in candidates if w.name == last_sync_worker[job.project_id]]
            candidates = preferred or candidates
        elif job.kind in ("library_import", "library_sync"):  # the Library's work, as syncs (library.py)
            roles, what = SYNCS, "syncs"
            candidates = [w for w in usable if w.role in SYNCS]
            reason = "no online worker takes syncs"
        else:
            roles, what = PLAYBOOKS, "playbooks"
            commit = project_archives.needed(job)
            candidates = [w for w in usable if w.role in PLAYBOOKS]
            reason = "no online worker takes playbooks"
            if candidates and commit is not None and job.project_revision is not None:
                if job.zone_id is None:
                    having = {
                        w.name
                        for w in candidates
                        if has_commit(session, w, job.project_id, job.project_revision, cache)
                    }
                    reason = f"no online worker has commit {job.project_revision[:12]} of the project yet"
                else:
                    reason = f"waiting for commit {commit[:12]} of the project for the zone's workers"
                if not project_archives.available(session, job.project_id, commit, cache):
                    candidates = [w for w in candidates if w.name in having]
            if len(candidates) > 1 and job.inventory_id is not None:
                gws = _inventory_gateways(session, job.inventory_id, cache)
                reaching = [w for w in candidates if not gateway_checks.unreachable(session, w, gws, now)]
                candidates = reaching or candidates
        if not candidates:
            if not any(w.role in roles for w in usable):
                reason = _other_version(others, roles, what) or reason
            if job.zone_id is not None and not usable:
                reason = f"no online worker in zone {_zone_name(session, job.zone_id, cache)}"
            if job.excluded_worker is not None:
                reason += f" (the machine's own, {job.excluded_worker}, can't update it)"
            job.pending_reason = reason
            job.no_worker_since = job.no_worker_since or now
            continue
        worker = min(candidates, key=lambda w: (_usage(w, load[w.name]), w.name not in having, w.name))
        load[worker.name] += 1
        if job.kind == "playbook" and job.template_id is not None and templates[job.template_id] == "free":
            templates[job.template_id] = "busy"
        job.assigned_worker, job.assigned_at, job.pending_reason = worker.name, now, None
        job.no_worker_since = None
        assigned.append((worker.name, str(job.id)))
    return assigned, ended


def _zone(session, job: m.Job, cache: dict) -> uuid.UUID | None:
    """The worker zone the job runs in (zones.py); project syncs and Library imports run in the main zone."""
    if job.kind == "inventory_sync" and job.inventory_source_id is not None:
        source = session.get(m.InventorySource, job.inventory_source_id)
        return source.zone_id if source is not None else None
    if job.kind == "library_sync" and job.library_remote_source_id is not None:
        remote = session.get(m.LibraryRemoteSource, job.library_remote_source_id)
        return remote.zone_id if remote is not None else None
    if job.kind != "playbook" or job.inventory_id is None:
        return None
    if "zones exist" not in cache:  # without zones, nothing to work out
        cache["zones exist"] = session.scalar(select(m.Zone.id).limit(1)) is not None
    if not cache["zones exist"]:
        return None
    key = ("zone", job.inventory_id, job.limit)
    if key not in cache:
        try:
            cache[key] = zones.job_zone(session, job.inventory_id, job.limit)
        except (zones.MixedZones, zones.LimitError) as e:
            cache[key] = e
    if isinstance(cache[key], Exception):
        raise cache[key]
    return cache[key]


def _zone_name(session, zone_id: uuid.UUID, cache: dict) -> str:
    key = ("zone name", zone_id)
    if key not in cache:
        zone = session.get(m.Zone, zone_id)
        cache[key] = zone.name if zone is not None else str(zone_id)
    return cache[key]


TEMPLATE_BUSY = "another job of this template isn't done yet"


def _usage(worker: m.Worker, jobs: int) -> float:
    """Its running and assigned jobs for each it runs at a time, so a bigger worker gets more."""
    return jobs / max(1, (worker.capacity or {}).get("jobs", 1))


def _template_state(session, template_id: uuid.UUID, live: list[m.Worker]) -> str:
    """ "simultaneous": its jobs may run at the same time; "busy": one is running or on a live worker's queue;
    "free": none is; "locked": another API instance is assigning its jobs, so they're looked at again next time.
    The template stays locked until the batch's commit, so two instances don't each assign one."""
    template = session.scalars(
        select(m.Template)
        .where(m.Template.id == template_id)
        .with_for_update(skip_locked=True, key_share=True, of=m.Template)
        .execution_options(populate_existing=True)
    ).first()
    if template is None:
        return "locked"
    if template.allow_simultaneous:
        return "simultaneous"
    queued = and_(m.Job.status == "pending", m.Job.assigned_worker.in_([w.name for w in live]))
    busy = session.scalars(
        select(m.Job.id)
        .where(m.Job.template_id == template_id, m.Job.kind == "playbook", or_(m.Job.status == "running", queued))
        .limit(1)
    ).first()
    return "busy" if busy is not None else "free"


def _inventory_gateways(session, inventory_id, cache: dict) -> set:
    """The gateways (or gateway groups) an inventory, its hosts and groups are set to, by hand or by its sources
    (cached per dispatch run)."""
    key = ("gateways", inventory_id)
    if key not in cache:
        hosts = select(m.Host.gateway_id).where(m.Host.inventory_id == inventory_id, m.Host.gateway_id.is_not(None))
        groups = select(m.Group.gateway_id).where(m.Group.inventory_id == inventory_id, m.Group.gateway_id.is_not(None))
        own = select(m.Inventory.gateway_id).where(m.Inventory.id == inventory_id, m.Inventory.gateway_id.is_not(None))
        # The sources' too: glodrik_gateway on hosts, groups and in "all", and their default fields.
        sourced = [
            select(c)
            .join(m.InventorySource, m.InventorySource.id == table.source_id)
            .where(m.InventorySource.inventory_id == inventory_id, c.is_not(None))
            for table, c in ((m.HostSource, m.HostSource.gateway_id), (m.GroupSource, m.GroupSource.gateway_id))
        ] + [
            select(c).where(m.InventorySource.inventory_id == inventory_id, c.is_not(None))
            for c in (m.InventorySource.gateway_id, m.InventorySource.all_gateway_id)
        ]
        cache[key] = set(session.scalars(hosts.union(groups, own, *sourced)))
    return cache[key]


def _wait(seconds: float) -> str:
    """How long a job waited, for its error: 1 h, 90 min, 45 s."""
    if seconds >= 3600 and seconds % 3600 == 0:
        return f"{int(seconds // 3600)} h"
    return f"{int(seconds // 60)} min" if seconds >= 60 else f"{int(seconds)} s"


def _end(session, job: m.Job, now: datetime, limit: timedelta) -> lifecycle.Finished:
    """A job no worker could take within the limit: an error naming why, as a timed-out job gets (a sync's
    waiting jobs fail with it)."""
    reason = job.pending_reason or "no eligible worker"
    return lifecycle.finish(
        session, job, "error", error=f"no worker could take it within {_wait(limit.total_seconds())}: {reason}"
    )


# A job assigned this long ago that its worker neither has on its queue nor started goes on the queue again.
RESEND_SECONDS = 60


def resend(sessions, v, keys: queue.Keys, offline_seconds: float, now: datetime | None = None) -> int:
    """Puts jobs whose queue entry got lost (a Valkey failover keeps only what reached the replica) on their
    worker's queue again; returns how many. A second entry does no harm: the API starts a job only once."""
    now = now or datetime.now(UTC)
    count = 0
    with sessions() as session:
        names = [w.name for w in live_workers(session, offline_seconds, now) if topology.current(w)]
        if not names:
            return 0
        waiting = session.execute(
            select(m.Job.id, QUEUE_KIND, m.Job.assigned_worker).where(
                m.Job.status == "pending",
                m.Job.assigned_worker.in_(names),
                m.Job.assigned_at < now - timedelta(seconds=RESEND_SECONDS),
            )
        ).all()
    by_worker: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for job_id, kind, worker in waiting:
        by_worker[worker].append((str(job_id), kind))
    for worker, jobs in by_worker.items():
        have = queue.queued(v, keys, worker)
        for job_id, kind in jobs:
            if job_id not in have:
                log.warning("job %s: not on worker %s's queue anymore; sending it again", job_id, worker)
                queue.assign(v, keys, worker, job_id, kind)
                count += 1
    return count


class Dispatcher(threading.Thread):
    """dispatch() every few seconds, and at once after wake()."""

    def __init__(
        self, sessions, v, keys: queue.Keys, offline_seconds: float, no_worker_seconds: float = 0, interval: float = 3.0
    ) -> None:
        super().__init__(name="glodrik-dispatcher", daemon=True)
        self.sessions, self.v, self.keys = sessions, v, keys
        self.offline_seconds, self.no_worker_seconds, self.interval = offline_seconds, no_worker_seconds, interval
        self.stopping, self.woken = threading.Event(), threading.Event()

    def run(self) -> None:
        while not self.stopping.is_set():
            self.woken.clear()
            try:
                dispatch(
                    self.sessions, self.v, self.keys, self.offline_seconds, no_worker_seconds=self.no_worker_seconds
                )
                resend(self.sessions, self.v, self.keys, self.offline_seconds)
            except Exception:  # noqa: BLE001 - keep the thread alive, retry
                log.exception("dispatch failed, retrying")
            self.woken.wait(self.interval)

    def wake(self) -> None:
        self.woken.set()

    def stop(self) -> None:
        self.stopping.set()
        self.woken.set()


def assign_preview(
    session,
    v,
    keys: queue.Keys,
    preview: m.VariablePreview,
    project_id,
    offline_seconds: float,
    now: datetime | None = None,
) -> bool:
    """Puts a variable preview on the queue of the least loaded online worker of the main zone that takes playbooks
    and has its commit or can get it (as a playbook job's); without one it fails at once, saying why. The caller
    commits first."""
    now = now or datetime.now(UTC)
    live = [w for w in live_workers(session, offline_seconds, now) if w.zone_id is None]
    candidates = [w for w in live if w.role in PLAYBOOKS and topology.current(w)]
    reason = "no online worker takes playbooks"
    if not candidates:
        reason = _other_version([w for w in live if not topology.current(w)], PLAYBOOKS, "playbooks") or reason
    cache: dict = {}
    if (
        candidates
        and preview.project_revision is not None
        and not project_archives.available(
            session, project_id, preview.project_content_revision or preview.project_revision, cache
        )
    ):
        candidates = [w for w in candidates if has_commit(session, w, project_id, preview.project_revision, cache)]
        reason = f"no online worker has commit {preview.project_revision[:12]} of the project yet"
    if not candidates:
        preview.status, preview.error, preview.finished_at = "failed", reason, now
        return False
    load = dict(
        session.execute(
            select(m.Job.assigned_worker, func.count())
            .where(m.Job.status.in_(("pending", "running")), m.Job.assigned_worker.in_([w.name for w in candidates]))
            .group_by(m.Job.assigned_worker)
        ).all()
    )
    worker = min(candidates, key=lambda w: (load.get(w.name, 0), w.name))
    preview.worker = worker.name
    session.commit()
    v.xadd(keys.previews(worker.name), {"preview_id": str(preview.id)}, maxlen=10_000, approximate=True)
    return True
