# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The frontends' figures (docs: design/observability.md, "Glodrik's metrics store"): each frontend container's
reporter (frontend/reporter) sends its CPU, memory and nginx's figures every interval through its nginx, which adds
the frontend's host name (X-Glodrik-Frontend). They go to the metrics store as component "frontend", and a
heartbeat (<prefix>:frontend:<host>, expiring) puts the frontend on the topology view.

Only the figures below are taken, so a report can't add series of its own. nginx only forwards reports from its
own container (its internal server listens on 127.0.0.1); someone who reaches the API directly could still send
figures under a frontend's name, which only changes graphs.
"""

from __future__ import annotations

import math
import re
from datetime import UTC, datetime

from . import metrics_store
from . import schemas as s

HEADER = "X-Glodrik-Frontend"
INSTANCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")
HEARTBEAT_SECONDS = 60
# name: (unit, the labels it may have and their values)
FIGURES: dict[str, tuple[str, dict[str, set[str]]]] = {
    "container.cpu.utilization": ("1", {}),
    "container.memory.usage": ("By", {}),
    "nginx.connections": ("{connection}", {"state": {"reading", "writing", "waiting"}}),
    "nginx.requests": ("{request}/s", {}),
}


def points(report: s.FrontendReportIn) -> list[dict]:
    """The report's known figures, with their units and labels as the store expects them."""
    out = []
    for p in report.points:
        unit, allowed = FIGURES.get(p.n, ("", {}))
        if not unit or not math.isfinite(p.v) or p.v < 0:
            continue
        if set(p.l) - set(allowed) or any(p.l[k] not in allowed[k] for k in p.l):
            continue
        out.append({"n": p.n, "u": unit, "l": dict(p.l), "v": p.v})
    return out


def record(v, keys, prefix: str, instance: str, report: s.FrontendReportIn, now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    found = points(report)
    if found:
        metrics_store.push(v, prefix)(
            {"component": "frontend", "instance": instance, "at": now.timestamp(), "points": found}
        )
    by = {(p["n"], p["l"].get("state")): p["v"] for p in found}
    key = keys.frontend(instance)
    details = {
        "instance": instance,
        "version": report.version,
        "seen_at": now.isoformat(),
        "connections": str(int(sum(v for (n, _), v in by.items() if n == "nginx.connections"))),
    }
    for name, field in (
        ("container.cpu.utilization", "cpu"),
        ("container.memory.usage", "memory"),
        ("nginx.requests", "requests"),
    ):
        if (name, None) in by:
            details[field] = str(by[(name, None)])
    pipe = v.pipeline()
    pipe.hsetnx(key, "started_at", now.isoformat())
    pipe.hset(key, mapping=details)
    pipe.expire(key, HEARTBEAT_SECONDS)
    pipe.execute()


def listing(v, keys) -> list[s.ComponentOut]:
    """The frontends that reported within the last minute."""
    out = []
    for key in sorted(v.scan_iter(keys.frontend("*"))):
        h = {k.decode(): val.decode() for k, val in v.hgetall(key).items()}
        if not h:
            continue
        details: dict = {k: h.get(k) for k in ("version", "seen_at", "started_at")}
        for k in ("cpu", "memory", "requests", "connections"):
            if k in h:
                details[k] = float(h[k])
        out.append(s.ComponentOut(name=h.get("instance", key.decode()), status="ok", details=details))
    return out
