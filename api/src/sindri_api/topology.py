"""The topology view (docs: design/workers.md): every component and its state.

Each API instance keeps a heartbeat in Valkey (<prefix>:api:<instance>, expiring), with its version and
background threads; topology() adds PostgreSQL, Valkey, Grafana and the workers with their copies.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import threading
import time
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta
from importlib import metadata

from sqlalchemy import select, text

from . import models as m
from . import queue
from . import schemas as s

log = logging.getLogger("sindri.topology")

HEARTBEAT_SECONDS = 15


def version() -> str:
    try:
        return metadata.version("sindri-api")
    except metadata.PackageNotFoundError:
        return "unknown"


class Heartbeat(threading.Thread):
    """This API instance's entry in Valkey, with the state of its background threads."""

    def __init__(self, v, keys: queue.Keys, threads: list[threading.Thread]) -> None:
        super().__init__(name="sindri-api-heartbeat", daemon=True)
        self.v, self.keys, self.threads = v, keys, threads
        self.instance = f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        self.started = datetime.now(UTC).isoformat()
        self.stopping = threading.Event()

    def beat(self) -> None:
        key = self.keys.api(self.instance)
        self.v.hset(key, mapping={
            "instance": self.instance, "host": socket.gethostname(), "version": version(), "started_at": self.started,
            "seen_at": datetime.now(UTC).isoformat(),
            "threads": json.dumps({t.name: t.is_alive() for t in self.threads}),
        })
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
        except Exception:  # noqa: BLE001 - best effort
            pass


def _api(v, keys: queue.Keys) -> list[s.ComponentOut]:
    out = []
    for key in sorted(v.scan_iter(keys.api("*"))):
        h = {k.decode(): val.decode() for k, val in v.hgetall(key).items()}
        if not h:
            continue
        threads = json.loads(h.get("threads", "{}"))
        dead = sorted(n for n, alive in threads.items() if not alive)
        out.append(s.ComponentOut(name=h.get("instance", key.decode()), status="warning" if dead else "ok",
                                  details={"host": h.get("host"), "version": h.get("version"),
                                           "started_at": h.get("started_at"), "seen_at": h.get("seen_at"),
                                           "threads": threads, "stopped_threads": dead}))
    return out


def _database(session) -> s.ComponentOut:
    try:
        row = session.execute(text(
            "SELECT current_setting('server_version'), pg_database_size(current_database()), "
            "(SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()), "
            "current_setting('max_connections')::int")).one()
    except Exception as e:  # noqa: BLE001 - shown in the view
        return s.ComponentOut(name="PostgreSQL", status="down", details={"error": str(e)[:300]})
    ver, size, conns, max_conns = row
    return s.ComponentOut(name="PostgreSQL", status="warning" if conns > 0.8 * max_conns else "ok",
                          details={"version": ver, "size_bytes": size, "connections": conns,
                                   "max_connections": max_conns})


def _valkey(v, keys: queue.Keys, workers: list[m.Worker]) -> s.ComponentOut:
    try:
        info = v.info()
        queues = {w.name: v.xlen(keys.worker(w.name)) for w in workers}
        events = v.xlen(keys.events)
    except Exception as e:  # noqa: BLE001 - shown in the view
        return s.ComponentOut(name="Valkey", status="down", details={"error": str(e)[:300]})
    return s.ComponentOut(name="Valkey", status="ok", details={
        "version": info.get("valkey_version") or info.get("redis_version"),
        "used_memory": info.get("used_memory"), "maxmemory": info.get("maxmemory"),
        "connected_clients": info.get("connected_clients"), "worker_queues": queues, "events": events})


def _grafana(settings, thread) -> s.ComponentOut:
    if not settings.grafana_url:
        return s.ComponentOut(name="Grafana", status="off", details={"configured": False})
    details: dict = {"configured": True, "url": settings.grafana_url}
    status = "ok"
    try:
        with urllib.request.urlopen(f"{settings.grafana_url}/api/health", timeout=3) as r:
            details["health"] = json.loads(r.read() or b"{}")
    except Exception as e:  # noqa: BLE001 - shown in the view
        status, details["error"] = "down", str(e)[:300]
    if thread is not None:
        if thread.last_ok_at:
            details["last_sync"] = datetime.fromtimestamp(thread.last_ok_at, UTC).isoformat()
        if thread.last_error:
            details["sync_error"] = thread.last_error
            status = "warning" if status == "ok" else status
    return s.ComponentOut(name="Grafana", status=status, details=details)


def workers(session, offline_seconds: float, now: datetime | None = None) -> list[s.WorkerOut]:
    now = now or datetime.now(UTC)
    names = dict(session.execute(select(m.Project.id, m.Project.name)).all())
    out = []
    for w in session.scalars(select(m.Worker).order_by(m.Worker.name)):
        o = s.WorkerOut.model_validate(w)
        o.online = w.last_seen_at >= now - timedelta(seconds=offline_seconds)
        copies = session.scalars(select(m.WorkerCopy).where(m.WorkerCopy.worker_id == w.id)).all()
        o.copies = sorted((s.CopyOut.model_validate(c).model_copy(update={"project_name": names.get(c.project_id, "")})
                           for c in copies), key=lambda c: c.project_name.casefold())
        out.append(o)
    return out


def topology(session, v, keys: queue.Keys, settings, grafana_thread) -> s.TopologyOut:
    started = time.monotonic()
    try:
        api = _api(v, keys)
    except Exception:  # noqa: BLE001 - Valkey down: the Valkey entry says so
        api = []
    ws = workers(session, settings.worker_offline_seconds)
    rows = session.scalars(select(m.Worker)).all()
    out = s.TopologyOut(api=api, database=_database(session), valkey=_valkey(v, keys, rows),
                        grafana=_grafana(settings, grafana_thread), workers=ws)
    log.debug("topology in %.3f s", time.monotonic() - started)
    return out
