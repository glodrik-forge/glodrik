# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gateway checks.

Every worker that takes playbooks checks each gateway it connects to directly with every heartbeat (15 s): a TCP
connection and the sshd's greeting. The heartbeat's answer names the gateways (targets), the next heartbeat brings
the results (record). Only each worker's latest check is kept; the figures over time are the worker's metrics
(glodrik.gateway.up, glodrik.gateway.check.duration).

A gateway's state comes from the checks of the workers online now, down or disabled ones too (states): ok when
they all reach it, warning when some can't, down when none can, off when none checked it lately. A gateway reached
through another isn't checked on its own: it has the state of the one it's reached through (down when that one
is). A gateway group isn't checked either: it's reachable while one of its members is (ok when all are, warning
when some aren't). Jobs prefer workers that reach their inventory's gateways (dispatch.py), and a job doesn't start on
a worker that can't reach a gateway its hosts use (the worker checks those again at the job's start).

A job gets one member of each gateway group its inventory uses (pick), when its worker fetches its spec: one the
worker's latest checks don't find down, of those the one with the fewest running jobs.
"""

from __future__ import annotations

import random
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
        for g in session.scalars(
            select(m.Gateway).where(m.Gateway.kind == "gateway", m.Gateway.via_id.is_(None)).order_by(m.Gateway.name)
        )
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
        if g.kind == "group":
            members = [state(x, seen | {g.id}).status for x in g.members if x.id not in seen]
            known = [x for x in members if x != "off"]
            up = sum(x != "down" for x in known)
            status = (
                "off" if not known else "down" if not up else "ok" if known.count("ok") == len(known) else "warning"
            )
            result = State(status)
        elif g.via_id is None:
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


def _failed(session, worker: m.Worker | None, now: datetime) -> dict[uuid.UUID, str]:
    """The gateways the worker's latest checks found down, with the error."""
    if worker is None:
        return {}
    return {
        c.gateway_id: c.error or "not reachable"
        for c in session.scalars(
            select(m.GatewayCheck).where(
                m.GatewayCheck.worker_id == worker.id,
                m.GatewayCheck.checked_at >= now - FRESH,
                m.GatewayCheck.ok.is_(False),
            )
        )
    }


def _why_down(g: m.Gateway, failed: dict[uuid.UUID, str], seen: frozenset = frozenset()) -> str | None:
    """Why the worker can't reach the gateway, or None: its check failed, the one it's reached through is down,
    all of a group's members are. Not checked yet counts as reachable."""
    if g.id in seen:
        return None
    seen = seen | {g.id}
    if g.kind == "group":
        why = [_why_down(x, failed, seen) for x in g.members]
        return "all its members are down" if why and all(why) else None
    if g.id in failed:
        return failed[g.id]
    if g.via is not None and _why_down(g.via, failed, seen) is not None:
        return f"{g.via.name}, which it's reached through, is down"
    return None


def unreachable(session, worker: m.Worker, gateway_ids: set[uuid.UUID], now: datetime) -> bool:
    """Did the worker's latest checks find one of these gateways (or one it's reached through) down? A gateway
    group is down when all its members are."""
    if not gateway_ids:
        return False
    failed = _failed(session, worker, now)
    if not failed:
        return False
    gateways = session.scalars(select(m.Gateway).where(m.Gateway.id.in_(gateway_ids)))
    return any(_why_down(g, failed) is not None for g in gateways)


def updating(session) -> set[uuid.UUID]:
    """The gateways whose machine is being updated (updates.py)."""
    return set(
        session.scalars(
            select(m.Machine.gateway_id)
            .join(m.UpdateStep, m.UpdateStep.machine_id == m.Machine.id)
            .where(m.UpdateStep.status.in_(("running", "verifying")), m.Machine.gateway_id.is_not(None))
        )
    )


def pick(session, group: m.Gateway, worker: m.Worker | None, job_id: uuid.UUID | None, now: datetime) -> m.Gateway:
    """A member of the gateway group for a job on the worker: of those the worker's latest checks don't find down,
    the one other running jobs use least (ties at random). ValueError, naming each member and why, if none is up."""
    failed = _failed(session, worker, now)
    up = [g for g in group.members if _why_down(g, failed) is None]
    if not up:
        why = "; ".join(f"{g.name}: {_why_down(g, failed)}" for g in group.members) or "it has no members"
        raise ValueError(
            f"gateway group {group.name}: no member is reachable from worker {worker.name if worker else '-'} ({why})"
        )
    busy = updating(session)
    up = [g for g in up if g.id not in busy] or up  # one that's about to restart only if there is no other
    load = dict.fromkeys((g.id for g in up), 0)
    others = select(m.Job.gateway_picks).where(m.Job.status == "running", m.Job.gateway_picks.is_not(None))
    if job_id is not None:
        others = others.where(m.Job.id != job_id)
    for picks in session.scalars(others):
        for gid in picks.values():
            if (key := uuid.UUID(gid)) in load:
                load[key] += 1
    least = min(load.values())
    return random.choice([g for g in up if load[g.id] == least])  # noqa: S311 (spreading load, not security)
