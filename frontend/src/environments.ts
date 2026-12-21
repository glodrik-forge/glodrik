// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Execution environments: their state from the latest inspection, images and registries, pull policies (docs:
// design/execution-environments.md). Shared by the list, the form and the page.
import {
  type EnvironmentUse,
  type ExecutionEnvironment,
  type Organization,
  PULL_POLICIES,
  type PullPolicy,
  type Team,
} from "./api";
import type { Owners } from "./owners";

/** An image reference as podman takes it (the API checks it the same way). */
export const IMAGE =
  /^[a-z0-9]([a-z0-9._-]*[a-z0-9])?(:[0-9]{1,5})?(\/[a-z0-9]([a-z0-9._/-]*[a-z0-9])?)*(:[A-Za-z0-9_][A-Za-z0-9_.-]{0,127})?(@sha256:[0-9a-f]{64})?$/;

/** What each pull policy means: the Pull field's help and the page's row. */
export const PULL_HELP: Record<PullPolicy, string> = {
  missing: "Workers pull it the first time they need it, and when an inspection is asked for.",
  always: "Workers pull it before every job: a moving tag such as latest is always current.",
  never: "Never pulled: it must be on every worker that runs playbooks already.",
};

/** The pull policies as menu options, in the form's order. */
export const PULL_OPTIONS = (Object.keys(PULL_POLICIES) as PullPolicy[]).map((value) => ({
  value,
  label: PULL_POLICIES[value],
}));

/** The registry an image comes from, as podman reads it. */
export function registryOf(image: string): string {
  const [first, ...rest] = image.split("/");
  return rest.length && (first!.includes(".") || first!.includes(":") || first === "localhost")
    ? first!
    : "docker.io";
}

/** A registry credential's host, as images name it. */
export const registryHost = (url: string | null) =>
  (url ?? "").replace(/^https:\/\//, "").replace(/\/$/, "");

/** An environment's state, from its latest inspection: what its badge, the State chart and filter say. */
export type EnvironmentState = "ready" | "lacking" | "failed" | "inspecting" | "waiting" | "never";

export const STATE_LABELS: Record<EnvironmentState, string> = {
  ready: "Ready",
  lacking: "Can't run jobs",
  failed: "Inspection failed",
  inspecting: "Inspecting",
  waiting: "Waiting for a worker",
  never: "Not inspected",
};

/** The states in the chart's and filter's order. */
export const STATES: EnvironmentState[] = [
  "ready",
  "lacking",
  "failed",
  "inspecting",
  "waiting",
  "never",
];

export function stateOf(ee: ExecutionEnvironment): EnvironmentState {
  if (ee.inspection_status === "running") return "inspecting";
  if (ee.inspection_status === "pending") return "waiting";
  if (ee.inspection_status === "failed") return "failed";
  if (!ee.inspection) return "never";
  return ee.missing.length ? "lacking" : "ready";
}

/** The badge's word: a lacking environment names what it lacks. */
export function stateWord(ee: ExecutionEnvironment): string {
  const state = stateOf(ee);
  return state === "lacking" ? `Lacks ${ee.missing.join(", ")}` : STATE_LABELS[state];
}

/** Whether an inspection is under way: the pages poll until it's done. */
export const inspecting = (ee: ExecutionEnvironment) =>
  ee.inspection_status === "pending" || ee.inspection_status === "running";

/** ansible-core's minor version (2.18), the chart's bar; "Not inspected" without one. */
export function coreMinor(ee: ExecutionEnvironment): string {
  const v = ee.inspection?.ansible_core;
  return v ? v.split(".").slice(0, 2).join(".") : "Not inspected";
}

/** The versions present, newest first, "Not inspected" last. */
export function coreVersions(ees: ExecutionEnvironment[]): string[] {
  const versions = [...new Set(ees.map(coreMinor))];
  const num = (v: string) => v.split(".").map(Number);
  return versions.sort((a, b) => {
    if (a === "Not inspected") return 1;
    if (b === "Not inspected") return -1;
    const [x, y] = [num(a), num(b)];
    return y[0]! - x[0]! || y[1]! - x[1]!;
  });
}

/** An environment as a menu choice: its name and ansible-core, its owner as the tag. */
export function environmentOption(ee: ExecutionEnvironment, owners: Owners) {
  const core = ee.inspection?.ansible_core ? ` · ansible-core ${ee.inspection.ansible_core}` : "";
  return { value: ee.id, label: `${ee.name}${core}`, badge: owners.ownerTag(ee) };
}

/** An environment in running text: environmentOption's label and owner. */
export function environmentLabel(ee: ExecutionEnvironment, owners: Owners): string {
  const o = environmentOption(ee, owners);
  return `${o.label} · ${o.badge}`;
}

/** Where a template's default execution environment comes from (Owners.inheritedTag names it). */
export type DefaultFrom = "team" | "organization" | "built_in";

/** What templates without an execution environment of their own run in, as the API works it out: the team's default,
 * else the organization's, else the built-in one. null: there's none (or they haven't loaded). */
export function environmentDefault(
  team: Pick<Team, "default_execution_environment_id"> | null | undefined,
  org: Pick<Organization, "id" | "default_execution_environment_id"> | null | undefined,
  ees: ExecutionEnvironment[] | undefined,
): { id: string; from: DefaultFrom } | null {
  if (team?.default_execution_environment_id)
    return { id: team.default_execution_environment_id, from: "team" };
  if (org?.default_execution_environment_id)
    return { id: org.default_execution_environment_id, from: "organization" };
  const builtIn = ees?.find((x) => x.built_in && x.organization_id === org?.id);
  return builtIn ? { id: builtIn.id, from: "built_in" } : null;
}

/** A use's kind and page (Used by, Delete). */
export const USE_LABELS: Record<EnvironmentUse["kind"], string> = {
  organization: "Organization default",
  team: "Team default",
  template: "Template",
  inventory_source: "Inventory source",
};
export function environmentUseLink(u: EnvironmentUse): string {
  switch (u.kind) {
    case "organization":
      return "/organization?tab=credentials";
    case "team":
      return `/teams/${u.id}`;
    case "template":
      return `/templates/${u.id}`;
    case "inventory_source":
      return `/inventories/${u.inventory_id}?tab=sources`;
  }
}
