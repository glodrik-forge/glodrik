// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Run commands (the API's commands.py): which team's built-in template may run on the chosen inventories, and the
 * limit for the chosen hosts or groups. */

import { type Capability, can, type Template, usableBy } from "./api";

export interface Target {
  id: string;
  name: string;
  organization_id: string;
  team_id: string | null;
  shared_team_ids?: string[];
  access?: Capability[];
}

/** The Run commands templates that can run on every one of the inventories: run on the template, the inventory in
 * its team's organization, its team may refer to it, and run or use on it. The inventories' own team's first, then
 * by team name (teamName). Without inventories (chosen in the launch), those of the organization's (organizationId)
 * teams that the user may run. */
export function runCommandsChoices(
  templates: Template[],
  inventories: Target[],
  organizationOf: (teamId: string) => string | undefined,
  teamName: (teamId: string) => string,
  organizationId?: string,
): Template[] {
  const owners = new Set(inventories.map((i) => i.team_id));
  const own = (t: Template) => (owners.size === 1 && owners.has(t.team_id) ? 0 : 1);
  return templates
    .filter(
      (t) =>
        t.built_in === "run_commands" &&
        can(t, "run") &&
        (inventories.length > 0 || organizationOf(t.team_id) === organizationId) &&
        inventories.every(
          (i) =>
            i.organization_id === organizationOf(t.team_id) &&
            usableBy(i, t.team_id) &&
            (can(i, "run") || can(i, "use")),
        ),
    )
    .sort((a, b) => own(a) - own(b) || teamName(a.team_id).localeCompare(teamName(b.team_id)));
}

/** Ansible's --limit for hosts or groups chosen by name: "all" for none. */
export function limitFor(names: string[]): string {
  return names.length ? names.join(":") : "all";
}
