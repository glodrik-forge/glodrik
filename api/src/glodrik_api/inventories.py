# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Inventory sources' claims and layers (docs: design/inventory-sources.md).

Every host, group, membership and nesting is claimed by its hand-made entry (manual) and by sources.
Variables come in layers: the hand-made one first, then each source's in the inventory's source order,
later ones winning, as with several -i on the command line.

apply() takes what `ansible-inventory --list --export` printed for one source and replaces that source's
claims with it, in the caller's transaction, with core statements: a sync isn't a change someone made,
so it isn't in the audit log row by row; its job records what changed.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import and_, delete, exists, false, func, insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from . import models as m
from . import source_types
from .schemas import ADDRESS_RE, GROUP_RE, HOST_RE, RESERVED_HOST_PREFIX, VarsOf, allowed_hint, bare, managed

# Connection settings a source reports that become fields instead of variables.
ADDRESS_VARS = ("ansible_host", "ansible_ssh_host")
PORT_VARS = ("ansible_port", "ansible_ssh_port")
PRIORITY_VAR = "ansible_group_priority"
MAX_WARNINGS = 50


class SyncError(ValueError):
    """The result can't be applied; the inventory stays as it was."""


@dataclass
class Changes:
    hosts_added: int = 0
    hosts_changed: int = 0
    hosts_removed: int = 0
    groups_added: int = 0
    groups_changed: int = 0
    groups_removed: int = 0
    warnings: list[str] = field(default_factory=list)

    def warn(self, text: str) -> None:
        if len(self.warnings) < MAX_WARNINGS:
            self.warnings.append(text)
        elif len(self.warnings) == MAX_WARNINGS:
            self.warnings.append("… more warnings left out")


# --- what is in effect ------------------------------------------------------------------------


@dataclass
class EffectiveHost:
    address: str
    port: int | None
    vars: dict[str, Any]
    sources: list[uuid.UUID]  # the claiming sources, in source order
    enabled: bool = True  # switched on by hand
    disabled_by: list[uuid.UUID] = field(default_factory=list)  # sources whose enabled variable disables it

    @property
    def active(self) -> bool:
        """In jobs' inventories."""
        return self.enabled and not self.disabled_by


@dataclass
class EffectiveGroup:
    vars: dict[str, Any]
    priority: int | None
    sources: list[uuid.UUID]


def credential_variables(cred: m.Credential) -> list[str]:
    """The environment variables a source credential sets in a sync."""
    if cred.kind in source_types.TYPES:
        return list(source_types.variables(cred.kind, "", "", ""))
    if cred.kind == "environment":
        return [e["name"] for e in cred.environment or ()]
    return []


def ordered_sources(session: Session, inventory_id: uuid.UUID) -> list[m.InventorySource]:
    return list(
        session.scalars(
            select(m.InventorySource)
            .where(m.InventorySource.inventory_id == inventory_id)
            .order_by(m.InventorySource.position, m.InventorySource.name)
        )
    )


def _order(session: Session, inventory_id: uuid.UUID) -> dict[uuid.UUID, int]:
    return {s.id: i for i, s in enumerate(ordered_sources(session, inventory_id))}


def effective_hosts(session: Session, hosts: list[m.Host]) -> dict[uuid.UUID, EffectiveHost]:
    """Address, port and variables in effect for each host, from its layers."""
    if not hosts:
        return {}
    order = _order(session, hosts[0].inventory_id)
    claims: dict[uuid.UUID, list[m.HostSource]] = {}
    for c in session.scalars(select(m.HostSource).where(m.HostSource.host_id.in_([h.id for h in hosts]))):
        claims.setdefault(c.host_id, []).append(c)
    out = {}
    for h in hosts:
        layers = sorted(claims.get(h.id, []), key=lambda c: order.get(c.source_id, 0))
        address, port = (h.address, h.port)
        merged = dict(h.vars) if h.manual else {}
        if not h.manual:
            address, port = h.name, None
        for c in layers:
            merged.update(c.vars)
            address = c.address or address
            port = c.port or port
        out[h.id] = EffectiveHost(
            address,
            port,
            merged,
            [c.source_id for c in layers],
            h.enabled,
            [c.source_id for c in layers if c.enabled is False],
        )
    return out


def active_hosts():
    """The condition for the hosts in jobs' inventories: switched on, and no source's claim disables them."""
    return m.Host.enabled & ~exists().where(m.HostSource.host_id == m.Host.id, m.HostSource.enabled.is_(False))


def refresh_enabled(session: Session, source: m.InventorySource) -> None:
    """Its claims' enabled again from the variables they hold, after its enabled variable or value changed."""
    for claim in session.scalars(select(m.HostSource).where(m.HostSource.source_id == source.id)):
        claim.enabled = enabled_claim(source, claim.vars)


TRUE_WORDS = frozenset({"true", "yes", "on", "1", "y", "t"})


def enabled_claim(source: m.InventorySource, vars_: dict[str, Any]) -> bool | None:
    """Whether the source's enabled variable (a dotted path into the host's variables) says the host is enabled:
    equal to enabled_value, or without one a true value (true, yes, on, 1, a non-zero number). None, which doesn't
    disable it, when the source has no enabled variable or the host hasn't got it."""
    if not source.enabled_var:
        return None
    value: Any = vars_
    for key in source.enabled_var.split("."):
        value = bare(value)
        if not isinstance(value, dict) or key not in value:
            return None
        value = value[key]
    value = bare(value)
    if source.enabled_value:
        return (str(value).lower() if isinstance(value, bool) else str(value)) == source.enabled_value
    if isinstance(value, str):
        return value.strip().lower() in TRUE_WORDS
    return bool(value) if isinstance(value, bool | int | float) else False


def effective_groups(session: Session, groups: list[m.Group]) -> dict[uuid.UUID, EffectiveGroup]:
    if not groups:
        return {}
    order = _order(session, groups[0].inventory_id)
    claims: dict[uuid.UUID, list[m.GroupSource]] = {}
    for c in session.scalars(select(m.GroupSource).where(m.GroupSource.group_id.in_([g.id for g in groups]))):
        claims.setdefault(c.group_id, []).append(c)
    out = {}
    for g in groups:
        layers = sorted(claims.get(g.id, []), key=lambda c: order.get(c.source_id, 0))
        merged = dict(g.vars) if g.manual else {}
        priority = g.priority if g.manual else None
        for c in layers:
            merged.update(c.vars)
            priority = c.priority if c.priority is not None else priority
        out[g.id] = EffectiveGroup(merged, priority, [c.source_id for c in layers])
    return out


def inventory_vars(session: Session, inventory_id: uuid.UUID) -> dict[str, Any]:
    """The variables for "all": the inventory's own (hand-made) first, then the sources' group_vars/all, in
    source order."""
    inv = session.get(m.Inventory, inventory_id)
    merged: dict[str, Any] = dict(inv.vars or {}) if inv is not None else {}
    for s in ordered_sources(session, inventory_id):
        merged.update(s.all_vars or {})
    return merged


def sourced_members(session: Session, group_id: uuid.UUID) -> tuple[set[uuid.UUID], set[uuid.UUID]]:
    """The hosts and child groups sources put into a group."""
    hosts = set(
        session.scalars(select(m.group_host_sources.c.host_id).where(m.group_host_sources.c.group_id == group_id))
    )
    children = set(
        session.scalars(select(m.group_child_sources.c.child_id).where(m.group_child_sources.c.parent_id == group_id))
    )
    return hosts, children


# --- applying a sync ---------------------------------------------------------------------------


@dataclass
class _Reported:
    hosts: dict[str, tuple[dict, str | None, int | None]]  # name: (vars, address, port)
    groups: dict[str, tuple[dict, int | None]]  # name: (vars, priority)
    members: set[tuple[str, str]]  # (group, host)
    children: set[tuple[str, str]]  # (parent, child)
    all_vars: dict


def _clean_vars(raw: Any, where: str, changes: Changes, of: VarsOf = "inventory") -> dict:
    if not isinstance(raw, dict):
        return {}
    left_out = set(managed(raw, of))
    dropped = sorted(left_out - {*ADDRESS_VARS, *PORT_VARS, PRIORITY_VAR})
    if dropped:
        changes.warn(
            f"{where}: ignored {', '.join(dropped)}{allowed_hint(dropped, of)}; Glodrik sets connections through "
            "credentials and gateways"
        )
    return {k: v for k, v in raw.items() if k not in left_out}


def _port(value: Any, where: str, changes: Changes) -> int | None:
    try:
        port = int(value)
    except TypeError, ValueError:
        port = 0
    if not 1 <= port <= 65535:
        changes.warn(f"{where}: ignored port {value!r}")
        return None
    return port


def parse(data: Any, changes: Changes) -> _Reported:
    """ansible-inventory --list --export output, checked and cleaned; what Glodrik can't hold is left out
    with a warning."""
    if not isinstance(data, dict):
        raise SyncError("the inventory isn't a JSON object")
    hostvars = (data.get("_meta") or {}).get("hostvars") or {}
    if not isinstance(hostvars, dict):
        raise SyncError("_meta.hostvars isn't a mapping")

    def host_ok(name: Any) -> bool:
        if isinstance(name, str) and HOST_RE.match(name) and not name.startswith(RESERVED_HOST_PREFIX):
            return True
        changes.warn(f"host {name!r} left out: not a name Glodrik can use (letters, digits, '.', '-', '_')")
        return False

    names = set(hostvars)
    groups_raw = {k: v for k, v in data.items() if k not in ("_meta", "all", "ungrouped")}
    for g in groups_raw.values():
        if isinstance(g, dict):
            names.update(h for h in g.get("hosts") or [] if isinstance(h, str))
    for h in (data.get("ungrouped") or {}).get("hosts") or []:
        names.add(h)
    names.update((data.get("all") or {}).get("hosts") or [])

    hosts: dict[str, tuple[dict, str | None, int | None]] = {}
    for name in sorted(names, key=str):
        if not host_ok(name):
            continue
        raw = hostvars.get(name) or {}
        raw = raw if isinstance(raw, dict) else {}
        where = f"host {name}"
        address = next((bare(raw[k]) for k in ADDRESS_VARS if k in raw), None)
        if address is not None and not (isinstance(address, str) and ADDRESS_RE.match(address)):
            changes.warn(f"{where}: ignored address {address!r}")
            address = None
        port_raw = next((bare(raw[k]) for k in PORT_VARS if k in raw), None)
        port = _port(port_raw, where, changes) if port_raw is not None else None
        hosts[name] = (_clean_vars(raw, where, changes, "host"), address, port)

    groups: dict[str, tuple[dict, int | None]] = {}
    members: set[tuple[str, str]] = set()
    children: set[tuple[str, str]] = set()
    for name in sorted(groups_raw):
        g = groups_raw[name]
        if not (GROUP_RE.match(name)):
            changes.warn(f"group {name!r} left out: not a group name Glodrik can use")
            continue
        g = g if isinstance(g, dict) else {}
        raw = g.get("vars") or {}
        raw = raw if isinstance(raw, dict) else {}
        priority = None
        if PRIORITY_VAR in raw:
            try:
                priority = int(bare(raw[PRIORITY_VAR]))
            except TypeError, ValueError:
                changes.warn(f"group {name}: ignored {PRIORITY_VAR} {raw[PRIORITY_VAR]!r}")
        groups[name] = (_clean_vars(raw, f"group {name}", changes), priority)
        members.update((name, h) for h in g.get("hosts") or [] if h in hosts)
        children.update((name, c) for c in g.get("children") or [] if isinstance(c, str))
    children = {(p, c) for p, c in children if c in groups and c != p}

    all_raw = (data.get("all") or {}).get("vars") or {}
    return _Reported(hosts, groups, members, children, _clean_vars(all_raw, "all", changes))


def apply(session: Session, source: m.InventorySource, data: Any, keep: bool = False) -> Changes:
    """Replace the source's claims by what it reported; with keep (some of its files weren't read, and the source's
    keep_if_unread), only add and change. Raises SyncError, changing nothing, if the result can't be used (the
    caller rolls back)."""
    changes = Changes()
    reported = parse(data, changes)
    _apply(session, source, reported, changes, keep)
    source.all_vars = {**(source.all_vars or {}), **reported.all_vars} if keep else reported.all_vars
    return changes


def remove(session: Session, source: m.InventorySource) -> Changes:
    """Drop all the source's claims, as an empty sync would (before deleting the source)."""
    changes = Changes()
    _apply(session, source, _Reported({}, {}, set(), set(), {}), changes)
    return changes


def _apply(session: Session, source: m.InventorySource, rep: _Reported, changes: Changes, keep: bool = False) -> None:
    inv_id, src_id = source.inventory_id, source.id
    session.flush()

    # Hosts.
    existing = {
        name: (hid, manual)
        for hid, name, manual in session.execute(
            select(m.Host.id, m.Host.name, m.Host.manual).where(m.Host.inventory_id == inv_id)
        )
    }
    claimed = {
        hid: (vars_, address, port, enabled)
        for hid, vars_, address, port, enabled in session.execute(
            select(
                m.HostSource.host_id, m.HostSource.vars, m.HostSource.address, m.HostSource.port, m.HostSource.enabled
            ).where(m.HostSource.source_id == src_id)
        )
    }
    new_hosts: list[dict[str, Any]] = [
        {"id": uuid.uuid4(), "inventory_id": inv_id, "name": n, "manual": False, "address": n, "port": None, "vars": {}}
        for n in rep.hosts
        if n not in existing
    ]
    if new_hosts:
        session.execute(insert(m.Host), new_hosts)
        existing.update({h["name"]: (h["id"], False) for h in new_hosts})
    host_ids = {n: existing[n][0] for n in rep.hosts}
    upserts = []
    for name, (vars_, address, port) in rep.hosts.items():
        hid = host_ids[name]
        enabled = enabled_claim(source, vars_)
        old = claimed.get(hid)
        if old is None:
            changes.hosts_added += 1
        elif old != (vars_, address, port, enabled):
            changes.hosts_changed += 1
        else:
            continue
        upserts.append(
            {"host_id": hid, "source_id": src_id, "vars": vars_, "address": address, "port": port, "enabled": enabled}
        )
    if upserts:
        stmt = pg_insert(m.HostSource).values(upserts)
        session.execute(
            stmt.on_conflict_do_update(
                index_elements=["host_id", "source_id"],
                set_={
                    "vars": stmt.excluded.vars,
                    "address": stmt.excluded.address,
                    "port": stmt.excluded.port,
                    "enabled": stmt.excluded.enabled,
                },
            )
        )
    gone = set(claimed) - set(host_ids.values())
    if gone and not keep:
        changes.hosts_removed = len(gone)
        session.execute(delete(m.HostSource).where(m.HostSource.source_id == src_id, m.HostSource.host_id.in_(gone)))

    # Groups.
    gexisting = {
        name: gid
        for gid, name in session.execute(select(m.Group.id, m.Group.name).where(m.Group.inventory_id == inv_id))
    }
    gclaimed = {
        gid: (vars_, prio)
        for gid, vars_, prio in session.execute(
            select(m.GroupSource.group_id, m.GroupSource.vars, m.GroupSource.priority).where(
                m.GroupSource.source_id == src_id
            )
        )
    }
    new_groups: list[dict[str, Any]] = [
        {"id": uuid.uuid4(), "inventory_id": inv_id, "name": n, "manual": False, "vars": {}}
        for n in rep.groups
        if n not in gexisting
    ]
    if new_groups:
        session.execute(insert(m.Group), new_groups)
        gexisting.update({g["name"]: g["id"] for g in new_groups})
    group_ids = {n: gexisting[n] for n in rep.groups}
    gupserts = []
    for name, (vars_, prio) in rep.groups.items():
        gid = group_ids[name]
        before = gclaimed.get(gid)
        if before is None:
            changes.groups_added += 1
        elif before != (vars_, prio):
            changes.groups_changed += 1
        else:
            continue
        gupserts.append({"group_id": gid, "source_id": src_id, "vars": vars_, "priority": prio})
    if gupserts:
        stmt = pg_insert(m.GroupSource).values(gupserts)
        session.execute(
            stmt.on_conflict_do_update(
                index_elements=["group_id", "source_id"],
                set_={"vars": stmt.excluded.vars, "priority": stmt.excluded.priority},
            )
        )
    ggone = set(gclaimed) - set(group_ids.values())
    if ggone and not keep:
        changes.groups_removed = len(ggone)
        session.execute(
            delete(m.GroupSource).where(m.GroupSource.source_id == src_id, m.GroupSource.group_id.in_(ggone))
        )

    # Memberships and nestings: the source's claims, then the rows in effect.
    _replace_links(
        session,
        src_id,
        m.group_host_sources,
        "group_id",
        "host_id",
        {(group_ids[g], host_ids[h]) for g, h in rep.members},
        keep,
    )
    _replace_links(
        session,
        src_id,
        m.group_child_sources,
        "parent_id",
        "child_id",
        {(group_ids[p], group_ids[c]) for p, c in rep.children},
        keep,
    )
    _sync_links(session, inv_id, m.group_hosts, m.group_host_sources, "group_id", "host_id")
    _sync_links(session, inv_id, m.group_children, m.group_child_sources, "parent_id", "child_id")

    # What no claim holds any more goes.
    session.execute(
        delete(m.Host).where(
            m.Host.inventory_id == inv_id, m.Host.manual.is_(False), ~exists().where(m.HostSource.host_id == m.Host.id)
        )
    )
    session.execute(
        delete(m.Group).where(
            m.Group.inventory_id == inv_id,
            m.Group.manual.is_(False),
            ~exists().where(m.GroupSource.group_id == m.Group.id),
        )
    )
    _check_cycles(session, inv_id)
    session.expire_all()


def _replace_links(
    session: Session, src_id: uuid.UUID, table, a: str, b: str, wanted: set[tuple[uuid.UUID, uuid.UUID]], keep: bool
) -> None:
    have = {(x, y) for x, y in session.execute(select(table.c[a], table.c[b]).where(table.c.source_id == src_id))}
    for x, y in set() if keep else have - wanted:
        session.execute(delete(table).where(table.c.source_id == src_id, table.c[a] == x, table.c[b] == y))
    add = wanted - have
    if add:
        session.execute(insert(table), [{a: x, b: y, "source_id": src_id} for x, y in add])


def _sync_links(session: Session, inv_id: uuid.UUID, table, claims, a: str, b: str) -> None:
    """Rows in effect = hand-made ones plus every source's claims, for this inventory's groups."""
    in_inventory = select(m.Group.id).where(m.Group.inventory_id == inv_id)
    claimed = select(claims.c[a], claims.c[b]).where(claims.c[a].in_(in_inventory)).distinct()
    stmt = pg_insert(table).from_select([a, b, "manual"], select(claimed.subquery(), false()))
    session.execute(stmt.on_conflict_do_nothing())
    session.execute(
        delete(table).where(
            table.c[a].in_(in_inventory),
            table.c.manual.is_(False),
            ~exists().where(and_(claims.c[a] == table.c[a], claims.c[b] == table.c[b])),
        )
    )


def _check_cycles(session: Session, inv_id: uuid.UUID) -> None:
    """Sources and hand-made nestings together must not form a cycle (Ansible would refuse it)."""
    edges: dict[uuid.UUID, list[uuid.UUID]] = {}
    names = dict(session.execute(select(m.Group.id, m.Group.name).where(m.Group.inventory_id == inv_id)).all())
    for p, c in session.execute(
        select(m.group_children.c.parent_id, m.group_children.c.child_id).where(
            m.group_children.c.parent_id.in_(list(names))
        )
    ):
        edges.setdefault(p, []).append(c)
    state: dict[uuid.UUID, int] = {}

    def visit(g: uuid.UUID) -> None:
        state[g] = 1
        for c in edges.get(g, []):
            if state.get(c) == 1:
                raise SyncError(f"groups {names[g]} and {names[c]} would contain each other")
            if c not in state:
                visit(c)
        state[g] = 2

    for g in edges:
        if g not in state:
            visit(g)


def exclusive_hosts(session: Session, source_id: uuid.UUID) -> int:
    """Hosts that only this source holds: what removing it deletes."""
    other = m.HostSource.__table__.alias()
    stmt = (
        select(func.count())
        .select_from(m.HostSource)
        .join(m.Host, m.Host.id == m.HostSource.host_id)
        .where(
            m.HostSource.source_id == source_id,
            m.Host.manual.is_(False),
            ~exists().where(and_(other.c.host_id == m.HostSource.host_id, other.c.source_id != source_id)),
        )
    )
    return session.scalar(stmt) or 0


__all__ = [
    "Changes",
    "SyncError",
    "apply",
    "remove",
    "effective_hosts",
    "effective_groups",
    "inventory_vars",
    "ordered_sources",
    "sourced_members",
    "exclusive_hosts",
]
