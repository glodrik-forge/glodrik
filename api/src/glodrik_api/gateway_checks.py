# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gateway checks (docs: design/workers.md, "Gateway checks").

Every worker that takes playbooks checks each gateway it connects to directly with every heartbeat (15 s): a TCP
connection and the sshd's greeting. The heartbeat's answer names the gateways (targets), the next heartbeat brings
the results (record). Only each worker's latest check is kept; the figures over time are the worker's metrics
(glodrik.gateway.up, glodrik.gateway.check.duration).

A gateway's state comes from the checks of the workers online now, down or disabled ones too (states): ok when
they all reach it, warning when some can't, down when none can, off when none checked it lately. A gateway reached
through another isn't checked on its own: it has the state of the one it's reached through (down when that one
is). Jobs prefer workers that reach their inventory's gateways (dispatch.py), and a job doesn't start on a worker
that can't reach a gateway its hosts use (the worker checks those again at the job's start).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from . import models as m
from . import schemas as s

# A check older than this doesn't count: about three missed heartbeats.
FRESH = timedelta(seconds=45)


def targets(session) -> list[s.GatewayTarget]:
    """The gateways workers check: those connected to directly."""
    return [
        s.GatewayTarget(id=g.id, address=g.address, port=g.port)
        for g in session.scalars(select(m.Gateway).where(m.Gateway.via_id.is_(None)).order_by(m.Gateway.name))
    ]


def record(session, worker: m.Worker, checks: list[s.GatewayCheckIn], now: datetime) -> None:
    """The worker's latest checks; those of gateways that no longer exist are dropped."""
    known = set(session.scalars(select(m.Gateway.id).where(m.Gateway.id.in_([c.gateway_id for c in checks]))))
    for c in checks:
        if c.gateway_id not in known:
            continue
        values = {"ok": c.ok, "error": None if c.ok else c.error, "seconds": c.seconds, "checked_at": now}
        session.execute(
            insert(m.GatewayCheck)
            .values(worker_id=worker.id, gateway_id=c.gateway_id, **values)
            .on_conflict_do_update(index_elements=["worker_id", "gateway_id"], set_=values)
        )


@dataclass
class State:
    status: str  # ok, warning, down, off
    checks: list[s.GatewayCheckOut] = field(default_factory=list)


def _fresh(session, workers: list[m.Worker], now: datetime) -> dict[uuid.UUID, list[s.GatewayCheckOut]]:
    """The workers' checks from the last FRESH seconds, by gateway."""
    names = {w.id: w.name for w in workers}
    out: dict[uuid.UUID, list[s.GatewayCheckOut]] = {}
    if not names:
        return out
    for c in session.scalars(
        select(m.GatewayCheck).where(m.GatewayCheck.worker_id.in_(names), m.GatewayCheck.checked_at >= now - FRESH)
    ):
        out.setdefault(c.gateway_id, []).append(
            s.GatewayCheckOut(
                worker=names[c.worker_id], ok=c.ok, error=c.error, seconds=c.seconds, checked_at=c.checked_at
            )
        )
    for checks in out.values():
        checks.sort(key=lambda c: c.worker)
    return out


def _status(checks: list[s.GatewayCheckOut]) -> str:
    if not checks:
        return "off"
    up = sum(c.ok for c in checks)
    return "ok" if up == len(checks) else "down" if not up else "warning"


def states(session, gateways: list[m.Gateway], workers: list[m.Worker], now: datetime) -> dict[uuid.UUID, State]:
    """Each gateway's state from the checks of workers (those online that take playbooks, whatever their state)."""
    fresh = _fresh(session, workers, now)
    by_id = {g.id: g for g in gateways}
    out: dict[uuid.UUID, State] = {}

    def state(g: m.Gateway, seen: frozenset = frozenset()) -> State:
        if g.id in out:
            return out[g.id]
        if g.via_id is None:
            result = State(_status(fresh.get(g.id, [])), fresh.get(g.id, []))
        else:
            outer = by_id.get(g.via_id) or g.via
            inner = state(outer, seen | {g.id}) if outer is not None and outer.id not in seen else State("off")
            result = State(inner.status)
        out[g.id] = result
        return result

    for g in gateways:
        state(g)
    return out


def unreachable(session, worker: m.Worker, gateway_ids: set[uuid.UUID], now: datetime) -> bool:
    """Did the worker's latest check find one of these gateways (or the one it's reached through) down?"""
    ids, todo = set(), list(gateway_ids)
    while todo:
        g = session.get(m.Gateway, todo.pop())
        if g is None or g.id in ids:
            continue
        ids.add(g.id)
        if g.via_id is not None:
            todo.append(g.via_id)
    if not ids:
        return False
    return (
        session.scalars(
            select(m.GatewayCheck.gateway_id).where(
                m.GatewayCheck.worker_id == worker.id,
                m.GatewayCheck.gateway_id.in_(ids),
                m.GatewayCheck.checked_at >= now - FRESH,
                m.GatewayCheck.ok.is_(False),
            )
        ).first()
        is not None
    )
