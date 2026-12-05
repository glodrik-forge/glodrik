# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The topology view (docs: design/workers.md): every component and its state.

Each API instance keeps a heartbeat in Valkey (<prefix>:api:<instance>, expiring), with its version and
background threads; topology() adds PostgreSQL, Valkey, the workers with their copies, the connection brokers
(one per running playbook job) and the gateways with how their hosts did in the last day's jobs. Gateways have
no heartbeat of their own: they only forward SSH, so their jobs are what tells.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from importlib import metadata

from sqlalchemy import func, select, text

from . import frontends, queue
from . import models as m
from . import schemas as s

log = logging.getLogger("glodrik.topology")

HEARTBEAT_SECONDS = 15
# The API's name in the topology (GLODRIK_API_NAME, default the hostname), and this process's among the API
# instances: its heartbeat's and its telemetry's (service.instance.id).
HOST = os.environ.get("GLODRIK_API_NAME") or socket.gethostname()
INSTANCE = f"{HOST}-{os.getpid()}-{uuid.uuid4().hex[:6]}"


def version() -> str:
    try:
        return metadata.version("glodrik-api")
    except metadata.PackageNotFoundError:
        return "unknown"


class Heartbeat(threading.Thread):
    """This API instance's entry in Valkey, with the state of its background threads."""

    def __init__(self, v, keys: queue.Keys, threads: list[threading.Thread]) -> None:
        super().__init__(name="glodrik-api-heartbeat", daemon=True)
        self.v, self.keys, self.threads = v, keys, threads
        self.instance = INSTANCE
        self.started = datetime.now(UTC).isoformat()
        self.stopping = threading.Event()

    def beat(self) -> None:
        key = self.keys.api(self.instance)
        self.v.hset(
            key,
            mapping={
                "instance": self.instance,
                "host": HOST,
                "version": version(),
                "started_at": self.started,
                "seen_at": datetime.now(UTC).isoformat(),
                "threads": json.dumps({t.name: t.is_alive() for t in self.threads}),
            },
        )
        self.v.expire(key, HEARTBEAT_SECONDS * 4)

    def run(self) -> None:
        while not self.stopping.is_set():
            try:
                self.beat()
            except Exception:  # noqa: BLE001 - Valkey may be down; the topology shows that
                log.warning("API heartbeat failed", exc_info=True)
            self.stopping.wait(HEARTBEAT_SECONDS)

    def stop(self) -> None:
        self.stopping.set()
        try:
            self.v.delete(self.keys.api(self.instance))
        except Exception:  # noqa: BLE001, S110 - Valkey may be down; the topology shows that
            pass


def _api(v, keys: queue.Keys) -> list[s.ComponentOut]:
    out = []
    for key in sorted(v.scan_iter(keys.api("*"))):
        h = {k.decode(): val.decode() for k, val in v.hgetall(key).items()}
        if not h:
            continue
        threads = json.loads(h.get("threads", "{}"))
        dead = sorted(n for n, alive in threads.items() if not alive)
        out.append(
            s.ComponentOut(
                name=h.get("instance", key.decode()),
                status="warning" if dead else "ok",
                details={
                    "host": h.get("host"),
                    "version": h.get("version"),
                    "started_at": h.get("started_at"),
                    "seen_at": h.get("seen_at"),
                    "threads": threads,
                    "stopped_threads": dead,
                },
            )
        )
    return out


def _database(session) -> s.ComponentOut:
    try:
        row = session.execute(
            text(
                "SELECT current_setting('server_version'), pg_database_size(current_database()), "
                "(SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()), "
                "current_setting('max_connections')::int"
            )
        ).one()
    except Exception as e:  # noqa: BLE001 - shown in the view
        return s.ComponentOut(name="PostgreSQL", status="down", details={"error": str(e)[:300]})
    ver, size, conns, max_conns = row
    return s.ComponentOut(
        name="PostgreSQL",
        status="warning" if conns > 0.8 * max_conns else "ok",
        details={"version": ver, "size_bytes": size, "connections": conns, "max_connections": max_conns},
    )


def _valkey(v, keys: queue.Keys, workers: list[m.Worker]) -> s.ComponentOut:
    try:
        info = v.info()
        queues = {w.name: v.xlen(keys.worker(w.name)) for w in workers}
        events = v.xlen(keys.events)
    except Exception as e:  # noqa: BLE001 - shown in the view
        return s.ComponentOut(name="Valkey", status="down", details={"error": str(e)[:300]})
    return s.ComponentOut(
        name="Valkey",
        status="ok",
        details={
            "version": info.get("valkey_version") or info.get("redis_version"),
            "used_memory": info.get("used_memory"),
            "maxmemory": info.get("maxmemory"),
            "connected_clients": info.get("connected_clients"),
            "worker_queues": queues,
            "events": events,
        },
    )


def workers(session, offline_seconds: float, now: datetime | None = None) -> list[s.WorkerOut]:
    now = now or datetime.now(UTC)
    names = dict(session.execute(select(m.Project.id, m.Project.name)).all())
    out = []
    for w in session.scalars(select(m.Worker).order_by(m.Worker.name)):
        o = s.WorkerOut.model_validate(w)
        o.online = w.last_seen_at >= now - timedelta(seconds=offline_seconds)
        copies = session.scalars(select(m.WorkerCopy).where(m.WorkerCopy.worker_id == w.id)).all()
        o.copies = sorted(
            (
                s.CopyOut.model_validate(c).model_copy(update={"project_name": names.get(c.project_id, "")})
                for c in copies
            ),
            key=lambda c: c.project_name.casefold(),
        )
        out.append(o)
    return out


GATEWAY_WINDOW = timedelta(days=1)


def _connections(metrics_engine) -> dict[str, dict]:
    """The brokers' connections per gateway in the last day, from the metrics store; none if it can't tell."""
    if metrics_engine is None:
        return {}
    from .metrics_store import Store

    try:
        return Store(metrics_engine).connections(datetime.now(UTC) - GATEWAY_WINDOW)
    except Exception:  # noqa: BLE001 - the store not there (yet): the jobs' results judge
        log.exception("couldn't read the gateways' connections")
        return {}


def brokers(session) -> list[s.BrokerOut]:
    jobs = session.scalars(
        select(m.Job).where(m.Job.status == "running", m.Job.kind == "playbook").order_by(m.Job.started_at)
    ).all()
    return [
        s.BrokerOut(
            job_id=j.id, number=j.number, template_name=j.template_name, worker=j.worker, started_at=j.started_at
        )
        for j in jobs
    ]


def _hosts_behind(session, gateways: list[m.Gateway]) -> dict[uuid.UUID, set[tuple[uuid.UUID, str]]]:
    """Per gateway, the (inventory, host name) pairs set to it: on the host, or on one of its groups or their
    parents when the host has none of its own (the job's own order picks between groups; close enough here)."""
    ids = [g.id for g in gateways]
    out: dict[uuid.UUID, set[tuple[uuid.UUID, str]]] = {i: set() for i in ids}
    own = {}
    for h in session.scalars(select(m.Host).where(m.Host.gateway_id.in_(ids))):
        out[h.gateway_id].add((h.inventory_id, h.name))
        own[h.id] = h.gateway_id
    groups = session.scalars(select(m.Group).where(m.Group.gateway_id.in_(ids))).all()
    if not groups:
        return out
    children: dict[uuid.UUID, list[uuid.UUID]] = {}
    for parent, child in session.execute(select(m.group_children.c.parent_id, m.group_children.c.child_id)):
        children.setdefault(parent, []).append(child)
    for g in groups:
        todo, seen = [g.id], set()
        while todo:
            gid = todo.pop()
            if gid in seen:
                continue
            seen.add(gid)
            todo += children.get(gid, [])
        rows = session.execute(
            select(m.Host.id, m.Host.inventory_id, m.Host.name, m.Host.gateway_id)
            .join(m.group_hosts, m.group_hosts.c.host_id == m.Host.id)
            .where(m.group_hosts.c.group_id.in_(seen))
        ).all()
        out[g.gateway_id].update((inv, name) for _hid, inv, name, gw in rows if gw is None)
    return out


def gateways(
    session, now: datetime | None = None, connections: dict[str, dict] | None = None
) -> list[s.GatewayStateOut]:
    """connections: the brokers' connections per gateway in the last day (metrics_store.Store.connections); a
    gateway they went through is judged by them, the others by their hosts' job results."""
    now = now or datetime.now(UTC)
    connections = connections or {}
    gws = session.scalars(select(m.Gateway).order_by(m.Gateway.name)).all()
    if not gws:
        return []
    teams = dict(session.execute(select(m.Team.id, m.Team.name)).all())
    orgs = dict(session.execute(select(m.Organization.id, m.Organization.name)).all())
    behind = _hosts_behind(session, gws)
    wanted = set().union(*behind.values())
    results: dict[tuple[uuid.UUID, str], tuple[int, int, datetime | None]] = {}
    if wanted:
        rows = session.execute(
            select(
                m.Job.inventory_id,
                m.JobHostSummary.host,
                func.count().filter(m.JobHostSummary.unreachable == 0),
                func.count().filter(m.JobHostSummary.unreachable > 0),
                func.max(m.Job.finished_at),
            )
            .join(m.Job, m.Job.id == m.JobHostSummary.job_id)
            .where(m.Job.finished_at >= now - GATEWAY_WINDOW, m.Job.inventory_id.in_({inv for inv, _ in wanted}))
            .group_by(m.Job.inventory_id, m.JobHostSummary.host)
        ).all()
        results = {(inv, host): (ok, bad, last) for inv, host, ok, bad, last in rows}
    out = []
    for g in gws:
        pairs = behind[g.id]
        found = [results[p] for p in pairs if p in results]
        reached, unreachable = sum(r[0] for r in found), sum(r[1] for r in found)
        last = max((r[2] for r in found if r[2]), default=None)
        measured = "jobs"
        if (c := connections.get(str(g.id))) is not None:
            # A refused login still went through the gateway; a host not reached may be the gateway's fault.
            reached, unreachable = (
                c.get("ok", 0) + c.get("auth_failed", 0),
                c.get("unreachable", 0) + c.get("failed", 0),
            )
            last, measured = c["last"], "connections"
        status = (
            "off"
            if not pairs and measured == "jobs"
            else "idle"
            if not reached + unreachable
            else "down"
            if not reached
            else "warning"
            if unreachable
            else "ok"
        )
        owner = teams.get(g.team_id, "?") if g.team_id else orgs.get(g.organization_id, "?")
        out.append(
            s.GatewayStateOut(
                id=g.id,
                name=g.name,
                address=g.address,
                port=g.port,
                via_id=g.via_id,
                owner=owner,
                hosts=len(pairs),
                reached=reached,
                unreachable=unreachable,
                last_used_at=last,
                status=status,
                measured=measured,
            )
        )
    return out


def topology(session, v, keys: queue.Keys, settings, metrics_engine=None) -> s.TopologyOut:
    started = time.monotonic()
    try:
        api = _api(v, keys)
    except Exception:  # noqa: BLE001 - Valkey down: the Valkey entry says so
        api = []
    ws = workers(session, settings.worker_offline_seconds)
    rows = session.scalars(select(m.Worker)).all()
    try:
        fronts = frontends.listing(v, keys)
    except Exception:  # noqa: BLE001 - as above
        fronts = []
    out = s.TopologyOut(
        api=api,
        frontends=fronts,
        database=_database(session),
        valkey=_valkey(v, keys, rows),
        workers=ws,
        brokers=brokers(session),
        gateways=gateways(session, connections=_connections(metrics_engine)),
    )
    log.debug("topology in %.3f s", time.monotonic() - started)
    return out
