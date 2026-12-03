// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The organization, its teams and groups (docs: design/users-and-permissions.md): what their pages share.
import type { Capability, Organization, OrgMember, PlaceSummary, Team } from "./api";
import type { IconKind } from "./kindIcons";

/** A group's directory groups as typed: one per line (or comma-separated), without blanks or repeats. */
export function directoryGroups(text: string): string[] {
  return [
    ...new Set(
      text
        .split(/[\n,]/)
        .map((x) => x.trim())
        .filter(Boolean),
    ),
  ];
}

/** The highest role capabilities amount to (a team's "Your role"); null: none on it, only inside it. */
export function roleOf(access: Capability[]): string | null {
  const has = (c: string) => access.includes(c as Capability);
  return has("admin")
    ? "Admin"
    : has("edit")
      ? "Editor"
      : has("test")
        ? "Tester"
        : has("run")
          ? "Operator"
          : has("use")
            ? "Use"
            : has("view")
              ? "Viewer"
              : null;
}

/** A Details tab's counts: what each is, its kind's icon, and where it opens: a list (a team's page chooses the team in
 * the sidebar first, so the list shows its), or an organization's teams and groups tab. */
export interface CountTile {
  key: keyof PlaceSummary;
  label: string;
  kind: IconKind;
  to: string;
}

export function countTiles(
  summary: PlaceSummary,
  ofTeam = false,
): (CountTile & { count: number })[] {
  const tiles: CountTile[] = [
    ...(ofTeam
      ? []
      : ([
          { key: "teams", label: "Teams", kind: "team", to: "?tab=teams" },
          { key: "groups", label: "Groups", kind: "group", to: "?tab=groups" },
        ] as CountTile[])),
    { key: "templates", label: "Templates", kind: "template", to: "/templates" },
    { key: "projects", label: "Projects", kind: "project", to: "/projects" },
    { key: "inventories", label: "Inventories", kind: "inventory", to: "/inventories" },
    { key: "credentials", label: "Credentials", kind: "credential", to: "/credentials" },
    {
      key: "environments",
      label: "Environments",
      kind: "execution_environment",
      to: "/environments",
    },
    { key: "notifiers", label: "Notifiers", kind: "notifier", to: "/notifications" },
  ];
  return tiles.map((t) => ({ ...t, count: summary[t.key] ?? 0 }));
}

/** Where a group's role is (its Roles tab): the scope's page, or its place in a list. */
export function grantLink(scopeType: string, id: string): string | null {
  switch (scopeType) {
    case "organization":
      return "/organization";
    case "team":
      return `/teams/${id}`;
    case "folder":
      return `/templates?folder=${id}`;
    case "template":
      return `/templates/${id}`;
    case "project":
      return `/projects/${id}`;
    case "inventory":
      return `/inventories/${id}`;
    case "credential":
      return `/credentials/${id}`;
    case "execution_environment":
      return `/environments/${id}`;
    default:
      return null;
  }
}

/** What removing a member from the organization takes from them, in words (the confirmation). */
export function memberLeaves(m: Pick<OrgMember, "groups" | "roles">): string {
  const parts: string[] = [];
  if (m.groups.length)
    parts.push(
      `leave ${m.groups.length === 1 ? "the group" : "the groups"} ${m.groups.map((g) => g.name).join(", ")}`,
    );
  if (m.roles.length)
    parts.push(
      `lose ${m.roles.length === 1 ? "their own role" : `their ${m.roles.length} own roles`} in the organization`,
    );
  return parts.length ? `They ${parts.join(" and ")}.` : "They lose access to the organization.";
}

/** A row of the Default credentials tab: the organization first, then its teams by name. source: where the hosts
 * without a credential of their own get theirs ("own", "organization" for a team without its own, or "none"). */
export interface DefaultRow {
  kind: "organization" | "team";
  id: string;
  name: string;
  credential: string | null;
  effective: string | null;
  source: "own" | "organization" | "none";
}

export function defaultRows(
  org: Pick<Organization, "id" | "name" | "default_credential_id">,
  teams: Pick<Team, "id" | "name" | "default_credential_id">[],
): DefaultRow[] {
  const orgDefault = org.default_credential_id ?? null;
  return [
    {
      kind: "organization",
      id: org.id,
      name: org.name,
      credential: orgDefault,
      effective: orgDefault,
      source: orgDefault ? "own" : "none",
    },
    ...[...teams]
      .sort((a, b) => a.name.localeCompare(b.name))
      .map((t): DefaultRow => {
        const own = t.default_credential_id ?? null;
        return {
          kind: "team",
          id: t.id,
          name: t.name,
          credential: own,
          effective: own ?? orgDefault,
          source: own ? "own" : orgDefault ? "organization" : "none",
        };
      }),
  ];
}
