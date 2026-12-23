// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Roles and scopes shared by the Permissions view (Permissions.tsx) and granting access (GrantAccess.tsx).
import { Flex } from "@patternfly/react-core";
import type { Grant, Removable, Role, ScopeType } from "../api";
import { rolePermissions } from "../removals";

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

type GrantRoleFields = Pick<Grant, "role" | "removes"> & Partial<Pick<Grant, "scope_type">>;

export function roleText(g: GrantRoleFields) {
  if (g.role === "removal") {
    return g.removes?.includes("view") ? "No permissions" : "Permission override";
  }
  if (!g.removes?.length || g.role === "admin") return ROLE_LABELS[g.role];
  return (
    rolePermissions(g.role, g.removes, g.scope_type)
      .map((p) => CAPABILITY_LABELS[p])
      .join(", ") || "No permissions"
  );
}

export function PermissionLabels({ permissions }: { permissions: Removable[] }) {
  if (!permissions.length) return <span className="glodrik-muted">No permissions</span>;
  return (
    <Flex gap={{ default: "gapXs" }}>
      {permissions.map((p) => (
        <span key={p} className="glodrik-role">
          {CAPABILITY_LABELS[p]}
        </span>
      ))}
    </Flex>
  );
}

export function GrantRole({ g }: { g: GrantRoleFields }) {
  if (g.role !== "removal" && g.role !== "admin" && g.removes?.length) {
    return <PermissionLabels permissions={rolePermissions(g.role, g.removes, g.scope_type)} />;
  }
  if (g.role === "removal" && g.removes?.includes("view")) {
    return <PermissionLabels permissions={[]} />;
  }
  return <span className="glodrik-role">{roleText(g)}</span>;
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
