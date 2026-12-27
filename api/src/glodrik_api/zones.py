# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Worker zones: the zone a job runs in.

A host's zone is its own (a source's glodrik_zone beats one set by hand), else the last of its groups in Ansible's
order (depth, ansible_group_priority, name) that has one, else the inventory's (a source's glodrik_zone in "all"
beats the inventory's set by hand), else the main zone (None). A job runs on one worker: the hosts its limit picks
must all be in one zone, or it ends with an error naming them. Inventory syncs and Library remote source syncs run
in their source's zone; project syncs and Library imports in the main zone."""

from __future__ import annotations

import fnmatch
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import inventories
from . import models as m


class LimitError(ValueError):
    """A limit the API can't work out the hosts of (Ansible would, but the zone can't be told)."""


@dataclass
class Tree:
    """An inventory's hosts and groups by name, as limits see them."""

    hosts: set[str]
    groups: dict[str, set[str]]  # name: its hosts, with those of its child groups at any depth

    def match(self, term: str) -> set[str]:
        if term in ("all", "*"):
            return set(self.hosts)
        if term in self.groups:
            return set(self.groups[term])
        if term in self.hosts:
            return {term}
        if term.startswith("~"):
            try:
                found = re.compile(term[1:])
            except re.error as e:
                raise LimitError(f"invalid regular expression in {term!r}: {e}") from None
            test = found.search
        elif set(term) & set("*?"):
            if "[" in term:
                raise LimitError(f"{term!r}: ranges and subscripts in a limit aren't supported with worker zones")
            test = re.compile(fnmatch.translate(term)).match
        elif "[" in term:
            raise LimitError(f"{term!r}: ranges and subscripts in a limit aren't supported with worker zones")
        else:
            return set()
        out = {h for h in self.hosts if test(h)}
        for name, members in self.groups.items():
            if test(name):
                out |= members
        return out


def _terms(limit: str) -> list[str]:
    """Ansible's split: on commas, else on colons (a regular expression stays whole)."""
    limit = limit.strip()
    if "," in limit:
        parts = limit.split(",")
    elif limit.startswith("~"):
        parts = [limit]
    else:
        parts = limit.split(":")
    return [p.strip() for p in parts if p.strip()]


def limit_hosts(tree: Tree, limit: str | None) -> set[str]:
    """The hosts a limit picks, as Ansible does: the terms joined, then each &term kept, then each !term left out.
    None or "" is every host. Raises LimitError for what it can't tell."""
    if not limit or not limit.strip():
        return set(tree.hosts)
    terms = _terms(limit)
    joined = [t for t in terms if t[0] not in "&!"]
    out: set[str] = set()
    for t in joined:
        out |= tree.match(t)
    if not joined:
        out = set(tree.hosts)
    for t in terms:
        if t[0] == "&":
            out &= tree.match(t[1:])
    for t in terms:
        if t[0] == "!":
            out -= tree.match(t[1:])
    return out


def load_tree(session: Session, inventory_id: uuid.UUID) -> tuple[Tree, list[m.Host], list[m.Group]]:
    """The inventory's hosts in jobs (switched on) and its groups."""
    hosts = list(session.scalars(select(m.Host).where(m.Host.inventory_id == inventory_id, inventories.active_hosts())))
    groups = list(session.scalars(select(m.Group).where(m.Group.inventory_id == inventory_id)))
    by_id = {h.id: h.name for h in hosts}
    gnames = {g.id: g.name for g in groups}
    members: dict[str, set[str]] = {g.name: set() for g in groups}
    for host_id, group_ids in inventories.host_groups(session, inventory_id).items():
        if host_id in by_id:
            for gid in group_ids:
                members[gnames[gid]].add(by_id[host_id])
    grouped = set().union(*members.values()) if members else set()
    members.setdefault("ungrouped", {h for h in by_id.values() if h not in grouped})
    return Tree(set(by_id.values()), members), hosts, groups


def _depths(session: Session, groups: list[m.Group]) -> dict[uuid.UUID, int]:
    """Each group's depth below "all": 1 for a top group, 1 + its deepest parent's otherwise."""
    ids = {g.id for g in groups}
    parents: dict[uuid.UUID, set[uuid.UUID]] = {}
    if ids:
        for p, c in session.execute(
            select(m.group_children.c.parent_id, m.group_children.c.child_id).where(
                m.group_children.c.child_id.in_(ids)
            )
        ):
            parents.setdefault(c, set()).add(p)
    out: dict[uuid.UUID, int] = {}

    def depth(g: uuid.UUID, path: frozenset) -> int:
        if g in out:
            return out[g]
        if g in path:  # a cycle: the API refuses them
            return 1
        d = 1 + max((depth(p, path | {g}) for p in parents.get(g, ())), default=0)
        out[g] = d
        return d

    for g in ids:
        depth(g, frozenset())
    return out


def host_zones(session: Session, inventory_id: uuid.UUID, hosts: list[m.Host], groups: list[m.Group]) -> dict:
    """Each host's zone id (None: the main zone)."""
    own = inventories.host_connections(session, hosts)
    by_group = {gid: c.zone_id for gid, c in inventories.group_connections(session, groups).items() if c.zone_id}
    whole = inventories.inventory_connection(session, inventory_id).zone_id
    order: dict[uuid.UUID, tuple] = {}
    if by_group:
        depths = _depths(session, groups)
        priorities = inventories.effective_groups(session, groups)
        for g in groups:
            prio = priorities[g.id].priority
            order[g.id] = (depths.get(g.id, 1), prio if prio is not None else 1, g.name)
    memberships = inventories.host_groups(session, inventory_id) if by_group else {}
    out: dict[uuid.UUID, uuid.UUID | None] = {}
    for h in hosts:
        zone = own[h.id].zone_id
        if zone is None:
            zoned = sorted((g for g in memberships.get(h.id, ()) if g in by_group), key=lambda g: order[g])
            zone = by_group[zoned[-1]] if zoned else whole
        out[h.id] = zone
    return out


class MixedZones(ValueError):
    """The hosts of a job are in more than one zone."""


def job_zone(session: Session, inventory_id: uuid.UUID, limit: str | None) -> uuid.UUID | None:
    """The zone of the hosts the limit picks (None: the main zone, also for no hosts). Raises MixedZones or
    LimitError."""
    tree, hosts, groups = load_tree(session, inventory_id)
    picked = limit_hosts(tree, limit)
    if not picked:
        return None
    chosen = [h for h in hosts if h.name in picked]
    zones = host_zones(session, inventory_id, chosen, groups)
    found = set(zones.values())
    if len(found) == 1:
        return found.pop()
    names = {z.id: z.name for z in session.scalars(select(m.Zone).where(m.Zone.id.in_([z for z in found if z])))}
    by_zone: dict[str, list[str]] = {}
    for h in chosen:
        by_zone.setdefault(names.get(zones[h.id], "main"), []).append(h.name)
    shown = "; ".join(
        f"{zone}: {', '.join(sorted(hs)[:3])}{f' and {len(hs) - 3} more' if len(hs) > 3 else ''}"
        for zone, hs in sorted(by_zone.items())
    )
    raise MixedZones(
        f"its hosts are in several worker zones ({shown}); a job runs in one zone: set a limit, or use gateways"
    )
