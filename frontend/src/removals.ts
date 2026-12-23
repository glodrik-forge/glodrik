// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import type { Grant, Removable, Role, ScopeType } from "./api";

const SCOPE_PERMISSIONS: Record<ScopeType, Removable[]> = {
  organization: ["view", "use", "run", "test", "edit"],
  team: ["view", "use", "run", "test", "edit"],
  folder: ["view", "run", "edit"],
  template: ["view", "run", "edit"],
  inventory: ["view", "use", "run", "test", "edit"],
  credential: ["view", "use", "edit"],
  gateway: ["view", "use", "edit"],
  project: ["view", "use", "edit"],
  execution_environment: ["view", "use", "edit"],
  namespace: ["view", "edit"],
};

const ROLE_PERMISSIONS: Record<Role, Removable[]> = {
  viewer: ["view"],
  use: ["view", "use"],
  operator: ["view", "run"],
  tester: ["view", "use", "test"],
  editor: ["view", "use", "run", "edit"],
  admin: ["view", "use", "run", "test", "edit"],
};

/** The grant's user or group (null: a team's share). */
function principalOf(g: Grant) {
  return g.group_id ? `group:${g.group_id}` : g.user_id ? `user:${g.user_id}` : null;
}

export function rolePermissions(role: Role, removes: Removable[], scope?: ScopeType | "system") {
  const permissions =
    scope && scope !== "system" ? SCOPE_PERMISSIONS[scope] : ROLE_PERMISSIONS[role];
  return permissions.filter(
    (p) => ROLE_PERMISSIONS[role].includes(p) && !removes.includes("view") && !removes.includes(p),
  );
}

export function assignmentPermissions(
  grants: Grant[],
  row: Grant,
  scope: { type: ScopeType; ownerTeam?: string | null },
  directRole?: Role,
) {
  const key = principalOf(row);
  const related = key ? grants.filter((g) => principalOf(g) === key) : [row];
  const direct = related.find((g) => !g.inherited);
  const canonical = direct ?? related[0];
  const supplied = new Set(
    related.flatMap((g) => {
      const role = g === direct ? (directRole ?? g.role) : g.role;
      return role === "removal" ? [] : ROLE_PERMISSIONS[role];
    }),
  );
  // An organization-owned resource gives its organization members View and Use by default.
  if (scope.ownerTeam === null && supplied.size > 0) {
    supplied.add("view");
    supplied.add("use");
  }
  const admin = related.some((g) => (g === direct ? (directRole ?? g.role) : g.role) === "admin");
  const inherited = new Set(related.flatMap((g) => (g.inherited ? (g.removes ?? []) : [])));
  const local = direct?.removes ?? [];
  const available = SCOPE_PERMISSIONS[scope.type].filter(
    (p) => supplied.has(p) && (admin || (!inherited.has("view") && !inherited.has(p))),
  );
  const effective = available.filter(
    (p) => admin || (!local.includes("view") && !local.includes(p)),
  );
  return {
    direct,
    canonical,
    hasInherited: related.some((g) => g.inherited),
    available,
    effective,
    admin,
    restricted: !admin && (inherited.size > 0 || local.length > 0),
  };
}

export function updateRestrictions(
  previous: Removable[],
  available: Removable[],
  allowed: Removable[],
): Removable[] {
  if (available.includes("view") && !allowed.includes("view")) return ["view"];
  return [
    ...previous.filter((p) => !available.includes(p)),
    ...available.filter((p) => !allowed.includes(p)),
  ];
}
