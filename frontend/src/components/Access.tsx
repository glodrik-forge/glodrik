// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Roles and scopes shared by the Permissions view (Permissions.tsx) and granting access (GrantAccess.tsx).
import type { Grant, Removable, Role, ScopeType } from "../api";

export const ROLE_LABELS: Record<Role, string> = {
  viewer: "Viewer",
  use: "Use",
  operator: "Operator",
  tester: "Tester",
  editor: "Editor",
  admin: "Admin",
};

export const CAPABILITY_LABELS: Record<Removable, string> = {
  view: "View",
  use: "Use",
  run: "Run",
  test: "Test",
  edit: "Edit",
};

/** A grant's role, and what it takes away: "Operator without Run", "Removed: Run", "No access". */
export function roleText(g: Pick<Grant, "role" | "removes">) {
  const gone = (g.removes ?? []).map((c) => CAPABILITY_LABELS[c]).join(", ");
  if (g.removes?.includes("view")) return g.role === "admin" ? ROLE_LABELS.admin : "No access";
  if (g.role === "removal") return `Removed: ${gone}`;
  if (!gone || g.role === "admin") return ROLE_LABELS[g.role];
  return `${ROLE_LABELS[g.role]} without ${gone}`;
}

/** A grant's role as a tag; dashed in red when it takes something away. */
export function GrantRole({ g }: { g: Pick<Grant, "role" | "removes"> }) {
  const removal = !!g.removes?.length && g.role !== "admin";
  return (
    <span className={`glodrik-role${removal ? " glodrik-role-removal" : ""}`}>{roleText(g)}</span>
  );
}

export interface Scope {
  type: ScopeType;
  id: string;
  name: string;
  organizationId: string;
  /** The user has admin here: may add, change and remove roles. */
  canAdmin: boolean;
  /** Its owner's team (null: the organization's): a team's credential, gateway, inventory, project or execution
   * environment can be shared with other teams of the organization. */
  ownerTeam?: string | null;
}

const SHAREABLE: ScopeType[] = [
  "credential",
  "gateway",
  "inventory",
  "project",
  "execution_environment",
  "namespace",
];
/** Can the scope be shared with another team? Only a team's credential, gateway, inventory, project or environment. */
export const shareable = (scope: Scope) => SHAREABLE.includes(scope.type) && !!scope.ownerTeam;
/** A grant's principal for people: the team, group or user. */
export const principalName = (g: Grant) =>
  g.grantee_team_name ?? g.group_name ?? g.user_display_name ?? g.username ?? "?";
