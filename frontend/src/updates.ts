// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Updates of Glodrik's own machines (the API's updates.py): what the installer registered, the releases available
// and the update under way, as the topology's Machines tab shows them.
import type { JobStatus } from "./api";

export interface Machine {
  id: string;
  name: string;
  services: string[];
  address: string | null;
  port: number | null;
  version: string;
  /** null: a machine without an API or a worker, such as a gateway. */
  online: boolean | null;
  zone_id: string | null;
  gateway_id: string | null;
  host_id: string | null;
  credential_id: string | null;
  /** The one its update uses: its own, the template's or a default. */
  credential_name: string | null;
  /** Why it can't be updated from the UI. */
  obstacle: string | null;
}

export interface Releases {
  installed: string;
  newest: string | null;
  newest_minor: string | null;
  checked_at: string | null;
  checking: boolean;
  error: string | null;
}

export type StepStatus = "pending" | "running" | "verifying" | "successful" | "failed" | "skipped";

export interface UpdateStep {
  id: string;
  machine_id: string | null;
  name: string;
  from_version: string;
  status: StepStatus;
  job_id: string | null;
  job_number: number | null;
  job_status: JobStatus | null;
  pending_reason: string | null;
  assigned_worker: string | null;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface UpdateRun {
  id: string;
  version: string;
  status: "running" | "successful" | "failed" | "stopped";
  stop_requested: boolean;
  trigger: string;
  launched_by: string | null;
  error: string | null;
  created_at: string;
  finished_at: string | null;
  steps: UpdateStep[];
}

export interface Machines {
  machines: Machine[];
  releases: Releases;
  /** The running update, else the last one. */
  run: UpdateRun | null;
  template_id: string | null;
  inventory_id: string | null;
}

export type UpdateTo = "minor" | "newest" | "version";

const SERVICES: Record<string, string> = {
  glodrik: "Glodrik",
  glodrik_workers: "Worker",
  glodrik_database: "Database",
  glodrik_gateways: "Gateway",
};
export const serviceNames = (m: Machine) => m.services.map((s) => SERVICES[s] ?? s).join(", ");

/** The versions to choose from: the newest of the installed minor version (the installed one when there is no newer),
 * the newest of all when that's another one, or a version typed in. */
export function updateChoices(r: Releases): { value: UpdateTo; label: string }[] {
  const minor = r.newest_minor ?? r.installed;
  return [
    {
      value: "minor",
      label: r.newest_minor ? `Glodrik ${minor}` : `The installed version again (${minor})`,
    },
    ...(r.newest && r.newest !== minor
      ? [{ value: "newest" as const, label: `Glodrik ${r.newest}` }]
      : []),
    { value: "version", label: "Another version" },
  ];
}

/** What the tab says about newer releases; an image tag such as "latest" is no release to compare them with. */
export function releasesText(r: Releases): string {
  const newer = [...new Set([r.newest_minor, r.newest].filter((v): v is string => Boolean(v)))];
  if (newer.length) return `Glodrik ${newer.join(" and ")} available`;
  if (!/^\d+\.\d+\.\d+/.test(r.installed)) return `Installed from the image tag ${r.installed}`;
  return r.checked_at ? "Glodrik is up to date" : "Not checked for newer versions yet";
}

/** What a step waits for, or why it failed. */
export function stepDetails(x: UpdateStep): string {
  if (x.error) return x.error;
  if (x.status === "verifying") return "Waiting for the new version to report";
  if (x.status !== "running" || x.job_status !== "pending") return "";
  if (x.pending_reason) return `Queued: ${x.pending_reason}`;
  return x.assigned_worker ? `Queued on the worker ${x.assigned_worker}` : "";
}

/** A step's or an update's state as a job status's badge, with its own word where that says more. */
export function updateLook(status: StepStatus | UpdateRun["status"]): {
  status: JobStatus;
  label?: string;
} {
  switch (status) {
    case "pending":
      return { status: "pending", label: "waiting" };
    case "verifying":
      return { status: "running", label: "checking" };
    case "skipped":
    case "stopped":
      return { status: "canceled", label: status };
    default:
      return { status };
  }
}
