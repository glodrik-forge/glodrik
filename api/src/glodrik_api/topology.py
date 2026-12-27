# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The topology view: every component and its state.

Each API instance keeps a heartbeat in Valkey (<prefix>:api:<instance>, expiring), with its version and
background threads; topology() adds PostgreSQL, Valkey, the workers with their copies, the connection brokers
(one per running playbook job) and the gateways with the workers' checks of them (gateway_checks.py) and the brokers'
connections through them in the last day.
"""

from __future__ import annotations

import functools
import json
import logging
import os
import socket
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from importlib import metadata

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from . import frontends, gateway_checks, inventories, queue, versions
from . import models as m
from . import schemas as s

log = logging.getLogger("glodrik.topology")

HEARTBEAT_SECONDS = 15
# The API's name in the topology (GLODRIK_API_NAME, default the hostname), and this process's among the API
# instances: its heartbeat's and its telemetry's (service.instance.id).
HOST = os.environ.get("GLODRIK_API_NAME") or socket.gethostname()
INSTANCE = f"{HOST}-{os.getpid()}-{uuid.uuid4().hex[:6]}"


@functools.cache
def version() -> str:
    try:
        return metadata.version("glodrik-api")
    except metadata.PackageNotFoundError:
        return "unknown"


def current(worker: m.Worker) -> bool:
    """The worker's version works with this API's (versions.py). Only those get work (dispatch.py)."""
    return versions.compatible(worker.version)


class Heartbeat(threading.Thread):
    """This API instance's entry in Valkey, with the state of its background threads, and its host's version in the
    database (api_hosts, for the level: versions.py)."""

    def __init__(self, v, keys: queue.Keys, threads: list[threading.Thread], sessions=None) -> None:
        super().__init__(name="glodrik-api-heartbeat", daemon=True)
        self.v, self.keys, self.threads, self.sessions = v, keys, threads, sessions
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

    def record(self) -> None:
        """This host's version in api_hosts."""
        if self.sessions is None:
            return
        row = {"name": HOST, "version": version(), "seen_at": datetime.now(UTC)}
        with self.sessions() as session:
            session.execute(insert(m.ApiHost).values(row).on_conflict_do_update(index_elements=["name"], set_=row))
            session.commit()

    def run(self) -> None:
        while not self.stopping.is_set():
            try:
                self.beat()
            except Exception:  # noqa: BLE001 - Valkey may be down; the topology shows that
                log.warning("API heartbeat failed", exc_info=True)
            try:
                self.record()
            except Exception:  # noqa: BLE001 - PostgreSQL may be down; the topology shows that
                log.warning("API heartbeat couldn't record the version", exc_info=True)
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


def _seen(w: m.Worker, offline_seconds: float, now: datetime) -> bool:
    """A heartbeat within offline_seconds: the worker is online, whatever its state."""
    return _seen_at(w.last_seen_at, offline_seconds, now)


def _seen_at(seen_at: datetime, offline_seconds: float, now: datetime) -> bool:
    return seen_at >= now - timedelta(seconds=offline_seconds)


def workers(session, offline_seconds: float, now: datetime | None = None) -> list[s.WorkerOut]:
    now = now or datetime.now(UTC)
    names = dict(session.execute(select(m.Project.id, m.Project.name)).all())
    out = []
    for w in session.scalars(select(m.Worker).order_by(m.Worker.name)):
        o = s.WorkerOut.model_validate(w)
        o.online = _seen(w, offline_seconds, now)
        o.other_version = not current(w)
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
    """Per gateway (or gateway group), the (inventory, host name) pairs set to it, by hand or by a source: on the
    host (or its sources' default), or on one of its groups or their parents when the host has none of its own (the
    job's own order picks between groups; close enough here), else on its inventory."""
    ids = {g.id for g in gateways}
    out: dict[uuid.UUID, set[tuple[uuid.UUID, str]]] = {i: set() for i in ids}
    if not ids:
        return out
    by_hand = [
        select(m.Host.inventory_id).where(m.Host.gateway_id.in_(ids)),
        select(m.Group.inventory_id).where(m.Group.gateway_id.in_(ids)),
        select(m.Inventory.id).where(m.Inventory.gateway_id.in_(ids)),
    ]
    sourced = [
        select(m.InventorySource.inventory_id)
        .join(table, table.source_id == m.InventorySource.id)
        .where(table.gateway_id.in_(ids))
        for table in (m.HostSource, m.GroupSource)
    ] + [
        select(m.InventorySource.inventory_id).where(c.in_(ids))
        for c in (m.InventorySource.gateway_id, m.InventorySource.all_gateway_id)
    ]
    for inv_id in set(session.scalars(by_hand[0].union(*by_hand[1:], *sourced))):
        hosts = session.scalars(select(m.Host).where(m.Host.inventory_id == inv_id)).all()
        groups = session.scalars(select(m.Group).where(m.Group.inventory_id == inv_id)).all()
        conns = inventories.connections_in_effect(session, inv_id, list(hosts), list(groups))
        memberships = inventories.host_groups(session, inv_id)
        for h in hosts:
            own = conns.hosts[h.id].gateway_id
            if own is not None:
                chosen = {own}
            else:
                chosen = {x for g in memberships.get(h.id, ()) if (x := conns.groups[g].gateway_id) is not None}
                if not chosen and conns.inventory.gateway_id is not None:
                    chosen = {conns.inventory.gateway_id}
            for gw in chosen & ids:
                out[gw].add((inv_id, h.name))
    return out


def gateways(
    session,
    checking: list[m.Worker],
    now: datetime | None = None,
    connections: dict[str, dict] | None = None,
) -> list[s.GatewayStateOut]:
    """Each gateway's state from the checks of the workers that check it (checking: online, taking playbooks;
    gateway_checks.py), and the brokers' connections through it in the last day (metrics_store.Store.connections):
    opened or a refused login count as reached (the gateway did its part), not reached or failed as unreachable."""
    now = now or datetime.now(UTC)
    connections = connections or {}
    gws = session.scalars(select(m.Gateway).order_by(m.Gateway.name)).all()
    if not gws:
        return []
    teams = dict(session.execute(select(m.Team.id, m.Team.name)).all())
    orgs = dict(session.execute(select(m.Organization.id, m.Organization.name)).all())
    behind = _hosts_behind(session, gws)
    states = gateway_checks.states(session, list(gws), checking, now)
    out = []
    for g in gws:
        c = connections.get(str(g.id)) or {}
        owner = teams.get(g.team_id, "?") if g.team_id else orgs.get(g.organization_id, "?")
        out.append(
            s.GatewayStateOut(
                id=g.id,
                name=g.name,
                kind=g.kind,
                address=g.address,
                port=g.port,
                via_id=g.via_id,
                member_ids=g.member_ids,
                owner=owner,
                hosts=len(behind[g.id]),
                reached=c.get("ok", 0) + c.get("auth_failed", 0),
                unreachable=c.get("unreachable", 0) + c.get("failed", 0),
                last_used_at=c.get("last"),
                status=states[g.id].status,
                checks=states[g.id].checks,
            )
        )
    return out


def topology(session, v, keys: queue.Keys, settings, metrics_engine=None) -> s.TopologyOut:
    started = time.monotonic()
    try:
        api = _api(v, keys)
    except Exception:  # noqa: BLE001 - Valkey down: the Valkey entry says so
        api = []
    from .dispatch import PLAYBOOKS  # dispatch imports app, which imports this module

    now = datetime.now(UTC)
    ws = workers(session, settings.worker_offline_seconds, now)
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
        gateways=gateways(
            session,
            # Every worker that checks, down or disabled too: they still reach the gateways or not.
            [w for w in rows if w.role in PLAYBOOKS and _seen(w, settings.worker_offline_seconds, now)],
            now,
            _connections(metrics_engine),
        ),
    )
    online_api = {c.details.get("host") for c in api}
    known = versions.hosts(session, now)
    out.level = versions.text(min(h.release for h in known))
    out.hosts = [
        s.VersionHostOut(
            kind=h.kind,
            name=h.name,
            version=h.version,
            online=h.name in online_api
            if h.kind == "api"
            else _seen_at(h.seen_at, settings.worker_offline_seconds, now),
            seen_at=h.seen_at,
        )
        for h in known
    ]
    log.debug("topology in %.3f s", time.monotonic() - started)
    return out
