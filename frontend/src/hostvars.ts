// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A host's variables as its jobs get them from the inventory: the inventory's (all) first, then its groups in
// Ansible's order (groups.ts), then the host's own; a later layer replaces a variable whole, as Ansible does by
// default. The worker hands Ansible exactly these layers, so this is what the playbook starts with.
import type { HostGroup } from "./groups";

export type VarOrigin =
  | { kind: "inventory" }
  | { kind: "group"; name: string; priority: number | null; via?: string }
  | { kind: "host" };

export interface HostVar {
  name: string;
  value: unknown;
  from: VarOrigin;
  /** The values it replaced, the one just below first. */
  overridden: { from: VarOrigin; value: unknown }[];
}

export function hostVars(inventory: Record<string, unknown>, groups: HostGroup[], own: Record<string, unknown>): HostVar[] {
  const layers: [VarOrigin, Record<string, unknown>][] = [
    [{ kind: "inventory" }, inventory],
    ...groups.map((g): [VarOrigin, Record<string, unknown>] => [
      { kind: "group", name: g.group.name, priority: g.group.priority, via: g.via }, g.group.vars]),
    [{ kind: "host" }, own],
  ];
  const out = new Map<string, HostVar>();
  for (const [from, vars] of layers) {
    for (const [name, value] of Object.entries(vars)) {
      const was = out.get(name);
      out.set(name, { name, value, from, overridden: was ? [{ from: was.from, value: was.value }, ...was.overridden] : [] });
    }
  }
  return [...out.values()].sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
}

/** The merged mapping, as the playbook sees it. */
export const merged = (vars: HostVar[]) => Object.fromEntries(vars.map((v) => [v.name, v.value]));
