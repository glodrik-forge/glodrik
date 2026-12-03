// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The groups a host is in, in the order Ansible merges their variables: a later group wins. Same order as
// glodrik-worker's spec.host_groups (credentials and gateways), so what the host page shows is what jobs do.
import type { Group } from "./api";

export interface HostGroup {
  group: Group;
  /** Levels below all: a top-level group is 1, its children 2. */
  depth: number;
  /** ansible_group_priority, 1 when not set (Ansible's default). */
  priority: number;
  /** For a group the host is in through a child group: that child (one of them). */
  via?: string;
}

export function hostGroups(host: string, groups: Group[]): HostGroup[] {
  return ordered(
    groups.filter((g) => g.hosts.includes(host)).map((g) => g.name),
    groups,
  );
}

/** A group's parents, also those it's in through them, in the same order (via: the parent it's in them through). */
export function groupAncestors(name: string, groups: Group[]): HostGroup[] {
  return ordered(
    groups.filter((g) => g.children.includes(name)).map((g) => g.name),
    groups,
  );
}

/** A group's hosts: its own, then those of its child groups at any depth (via: the child group of its own). */
export function groupHosts(group: Group, groups: Group[]): { name: string; via?: string }[] {
  const byName = new Map(groups.map((g) => [g.name, g]));
  const out = new Map<string, string | undefined>(group.hosts.map((h) => [h, undefined]));
  const seen = new Set([group.name]);
  const todo: [string, string][] = group.children.map((c) => [c, c]);
  while (todo.length) {
    const [name, via] = todo.shift()!;
    if (seen.has(name)) continue;
    seen.add(name);
    const g = byName.get(name);
    if (!g) continue;
    for (const h of g.hosts) if (!out.has(h)) out.set(h, via);
    todo.push(...g.children.map((c): [string, string] => [c, via]));
  }
  return [...out.entries()]
    .map(([name, via]) => ({ name, via }))
    .sort(
      (a, b) =>
        Number(!!a.via) - Number(!!b.via) || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0),
    );
}

/** The groups the names are in (themselves and their parents, at any depth), in Ansible's order. */
function ordered(seed: string[], groups: Group[]): HostGroup[] {
  const byName = new Map(groups.map((g) => [g.name, g]));
  const parents = new Map<string, string[]>(groups.map((g) => [g.name, []]));
  for (const g of groups) for (const c of g.children) parents.get(c)?.push(g.name);

  const depths = new Map<string, number>();
  const depth = (name: string, path: Set<string>): number => {
    const known = depths.get(name);
    if (known !== undefined) return known;
    if (path.has(name)) return 1; // a cycle: the API refuses them, so only stale data gets here
    const next = new Set(path).add(name);
    const d = 1 + Math.max(0, ...(parents.get(name) ?? []).map((p) => depth(p, next)));
    depths.set(name, d);
    return d;
  };

  const via = new Map<string, string | undefined>();
  const todo: [string, string | undefined][] = seed.map((name) => [name, undefined]);
  while (todo.length) {
    const [name, through] = todo.shift()!;
    if (via.has(name)) continue;
    via.set(name, through);
    for (const p of parents.get(name) ?? []) todo.push([p, through ?? name]);
  }

  return [...via.entries()]
    .map(([name, through]) => ({
      group: byName.get(name)!,
      depth: depth(name, new Set()),
      via: through,
      priority: byName.get(name)!.priority ?? 1,
    }))
    .sort(
      (a, b) =>
        a.depth - b.depth ||
        a.priority - b.priority ||
        (a.group.name < b.group.name ? -1 : a.group.name > b.group.name ? 1 : 0),
    );
}
