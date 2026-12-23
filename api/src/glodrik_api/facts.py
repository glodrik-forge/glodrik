# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The fact cache: a job of a template with it on gets its hosts' stored facts (Ansible's fact cache, jsonfile,
written by the worker) and stores what the playbook gathered or cached (set_fact cacheable) at its end. A host keeps
its newest facts and a list of what jobs changed in them; facts newer than the settings' fact_cache_hours go to the
next jobs, older ones only show on the host page."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import inventories
from . import models as m

MAX_BYTES = 1024 * 1024  # one host's facts as JSON; larger ones aren't stored (the job says so)
KEEP_CHANGES = 50  # of each host, the newest
MAX_CHANGES = 200  # paths in one change; more are counted, not listed
MAX_VALUE = 300  # characters of a value in a change, as JSON

# Facts that change on every run: left out of the changes (not of the facts). Top-level names, and names inside
# each element of a list or each value of a dict.
VOLATILE = {
    "ansible_date_time",
    "ansible_uptime_seconds",
    "ansible_memfree_mb",
    "ansible_swapfree_mb",
    "ansible_loadavg",
    "ansible_memory_mb",
    "_ansible_facts_gathered",
    "gather_subset",
    "module_setup",
    "ansible_env",  # the Ansible session's environment (its SSH connection, the job's directories), not the host's
}
VOLATILE_INSIDE = {
    "ansible_mounts": {"size_available", "block_available", "block_used", "inode_available", "inode_used"},
}
VOLATILE_LVM = {"free_g", "size_g"}  # ansible_lvm: vgs and lvs
UNORDERED = {"ansible_virtualization_tech_guest", "ansible_virtualization_tech_host"}  # made from sets


def for_spec(session: Session, job: m.Job, hours: float) -> dict[str, Any] | None:
    """The job spec's fact_cache: {timeout (seconds, 0: none), facts: {host: {facts, gathered_at}}} of the inventory's
    enabled hosts whose facts are new enough; None if the job doesn't use the cache."""
    if not job.fact_cache or job.inventory_id is None:
        return None
    query = (
        select(m.Host.name, m.HostFacts.facts, m.HostFacts.gathered_at)
        .join(m.HostFacts, m.HostFacts.host_id == m.Host.id)
        .where(m.Host.inventory_id == job.inventory_id, inventories.active_hosts())
    )
    if hours > 0:
        query = query.where(m.HostFacts.gathered_at >= datetime.now(UTC) - timedelta(hours=hours))
    return {
        "timeout": int(hours * 3600),
        "facts": {name: {"facts": facts, "gathered_at": at.isoformat()} for name, facts, at in session.execute(query)},
    }


def store(session: Session, job: m.Job, reported: dict[str, Any], now: datetime | None = None) -> list[str]:
    """Stores the facts a job reported ({host name: facts}, those it gathered or changed), for the inventory's hosts
    of those names; returns warnings for the job."""
    if not job.fact_cache or job.inventory_id is None or not reported:
        return []
    now = now or datetime.now(UTC)
    hosts = {
        h.name: h
        for h in session.scalars(
            select(m.Host).where(m.Host.inventory_id == job.inventory_id, m.Host.name.in_(list(reported)))
        )
    }
    too_large = []
    for name, new in sorted(reported.items()):
        host = hosts.get(name)
        if host is None or not isinstance(new, dict):
            continue  # added at run time (add_host), or gone meanwhile
        if len(json.dumps(new)) > MAX_BYTES:
            too_large.append(name)
            continue
        row = session.get(m.HostFacts, host.id, with_for_update=True)
        if row is None:
            session.add(m.HostFacts(host_id=host.id, facts=new, gathered_at=now, job_id=job.id))
            continue
        if changes := diff(row.facts, new):
            session.add(m.HostFactChange(id=uuid.uuid4(), host_id=host.id, job_id=job.id, time=now, changes=changes))
            _prune(session, host.id)
        row.facts, row.gathered_at, row.job_id = new, now, job.id
    if not too_large:
        return []
    names = ", ".join(too_large[:10]) + (f" and {len(too_large) - 10} more" if len(too_large) > 10 else "")
    size = f"{MAX_BYTES // 1024 // 1024} MiB" if MAX_BYTES >= 1024 * 1024 else f"{MAX_BYTES // 1024} KiB"
    return [f"facts larger than {size} weren't stored: {names}"]


def _prune(session: Session, host_id: uuid.UUID) -> None:
    session.flush()
    kept = (
        select(m.HostFactChange.id)
        .where(m.HostFactChange.host_id == host_id)
        .order_by(m.HostFactChange.time.desc(), m.HostFactChange.id)
        .limit(KEEP_CHANGES)
    )
    session.execute(
        delete(m.HostFactChange).where(m.HostFactChange.host_id == host_id, m.HostFactChange.id.not_in(kept))
    )


def stable(facts: dict[str, Any]) -> dict[str, Any]:
    """The facts without those that change on every run (VOLATILE)."""
    out: dict[str, Any] = {}
    for key, value in facts.items():
        if key in VOLATILE:
            continue
        if key in VOLATILE_INSIDE and isinstance(value, (list, dict)):
            drop = VOLATILE_INSIDE[key]
            if isinstance(value, dict):
                value = {k: v for k, v in value.items() if k not in drop}
            else:
                value = [{k: v for k, v in x.items() if k not in drop} if isinstance(x, dict) else x for x in value]
        elif key in UNORDERED and isinstance(value, list):
            value = sorted(value, key=str)
        elif key == "ansible_lvm" and isinstance(value, dict):
            value = {
                part: {n: _without(v, VOLATILE_LVM) for n, v in items.items()} if isinstance(items, dict) else items
                for part, items in value.items()
            }
        out[key] = value
    return out


def _without(value: Any, drop: set[str]) -> Any:
    return {k: v for k, v in value.items() if k not in drop} if isinstance(value, dict) else value


def diff(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    """What changed from before to after, by path (dicts are followed, lists compared whole): [{path, before,
    after}], a value None where the fact didn't exist; at most MAX_CHANGES, then one {path: "…", more: n}."""
    out: list[dict[str, Any]] = []
    _diff(stable(before), stable(after), [], out)
    if len(out) > MAX_CHANGES:
        out = [*out[:MAX_CHANGES], {"path": "…", "more": len(out) - MAX_CHANGES}]
    return out


def _diff(a: Any, b: Any, path: list[str], out: list[dict[str, Any]]) -> None:
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(set(a) | set(b), key=str):
            if key not in b:
                out.append({"path": _path([*path, key]), "before": _short(a[key]), "after": None})
            elif key not in a:
                out.append({"path": _path([*path, key]), "before": None, "after": _short(b[key])})
            elif a[key] != b[key]:
                _diff(a[key], b[key], [*path, key], out)
        return
    if a != b:
        out.append({"path": _path(path), "before": _short(a), "after": _short(b)})


def _path(parts: list[str]) -> str:
    return ".".join(str(p) for p in parts)


def _short(value: Any) -> Any:
    """A value for a change: as it is if short, else its JSON cut to MAX_VALUE characters."""
    text = json.dumps(value, sort_keys=True)
    return value if len(text) <= MAX_VALUE else text[: MAX_VALUE - 1] + "…"


def expired(row: m.HostFacts, hours: float, now: datetime | None = None) -> bool:
    return hours > 0 and row.gathered_at < (now or datetime.now(UTC)) - timedelta(hours=hours)
