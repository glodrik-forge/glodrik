// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { FINISHED, type Host, type Inventory, type InventorySource } from "./api";
import type { ProjectState } from "./projects";

/** A source's state, as a project's: from its last sync. A canceled sync leaves the last result in place. */
export type SourceState = Exclude<ProjectState, "local">;

export function sourceState(src: Pick<InventorySource, "sync_status" | "synced_at">): SourceState {
  const s = src.sync_status;
  if (s && !FINISHED.includes(s)) return "syncing";
  if (s === "failed" || s === "error") return "failed";
  return src.synced_at ? "synced" : "never";
}

/** What syncs it besides a user, as phrases after "Syncs …"; empty: only users. */
export function sourceTriggers(
  src: Pick<InventorySource, "sync_after_project" | "update_on_launch" | "update_cache_seconds">,
): string[] {
  const out: string[] = [];
  if (src.sync_after_project) out.push("after the project");
  if (src.update_on_launch) {
    out.push(
      src.update_cache_seconds ? `on launch (${src.update_cache_seconds} s cache)` : "on launch",
    );
  }
  return out;
}

/** manual: no sources (labelled "Direct"); sourced: hosts from sources only; mixed: sources and direct hosts. */
export type InventoryType = "manual" | "sourced" | "mixed";
export const TYPE_LABELS: Record<InventoryType, string> = {
  manual: "Direct",
  sourced: "Sourced",
  mixed: "Mixed",
};

export function inventoryType(
  inv: Pick<Inventory, "sources" | "manual_host_count">,
): InventoryType {
  if (!inv.sources.length) return "manual";
  return inv.manual_host_count ? "mixed" : "sourced";
}

/** An inventory's source status: the worst of its sources' (syncing first, then failed, not synced, synced), or
 * "none" without sources. */
export type InventorySyncState = SourceState | "none";
export const INVENTORY_STATE_LABELS: Record<InventorySyncState, string> = {
  synced: "Synced",
  syncing: "Syncing",
  failed: "Sync failed",
  never: "Never synced",
  none: "No sources",
};

export function inventorySyncState(inv: Pick<Inventory, "sources">): InventorySyncState {
  const states = inv.sources.map(sourceState);
  if (!states.length) return "none";
  for (const st of ["syncing", "failed", "never"] as const) if (states.includes(st)) return st;
  return "synced";
}

/** When the latest sync of any of its sources started, or null. */
export function lastSyncStarted(inv: Pick<Inventory, "sources">): string | null {
  const times = inv.sources
    .map((x) => x.sync_started_at ?? x.synced_at)
    .filter((t): t is string => !!t);
  return times.length ? times.reduce((a, b) => (a > b ? a : b)) : null;
}

/** Where a host or group comes from (the Hosts and Groups tabs' Origin chart and filter): set directly in Glodrik (the
 * UI or the API), reported by sources, or both. */
export type EntryOrigin = "direct" | "sourced" | "both";
export const ORIGIN_LABELS: Record<EntryOrigin, string> = {
  direct: "Direct",
  sourced: "From sources",
  both: "Both",
};

export function originOf(x: { manual: boolean; sources: unknown[] }): EntryOrigin {
  if (!x.sources.length) return "direct";
  return x.manual ? "both" : "sourced";
}

/** A host's latest result on the inventory (GET /inventories/{id}/host-results), "none" before any job ran on it. */
export type LastResult = "failed" | "unreachable" | "changed" | "ok" | "none";
export const LAST_RESULT_LABELS: Record<LastResult, string> = {
  failed: "failed",
  unreachable: "unreachable",
  changed: "changed",
  ok: "ok",
  none: "not run yet",
};

/** Whether jobs use a host: "on", switched "off" by hand, or disabled by a "source" (its enabled variable). */
export type HostState = "on" | "off" | "source";
export const HOST_STATE_LABELS: Record<HostState, string> = {
  on: "Enabled",
  off: "Switched off",
  source: "Disabled by a source",
};

export function hostState(h: Pick<Host, "enabled" | "disabled_by">): HostState {
  if (!h.enabled) return "off";
  return h.disabled_by.length ? "source" : "on";
}

/** A source's enabled variable: empty, or a variable name with dotted keys into it (runtime.powerState). */
export function validEnabledVar(v: string): boolean {
  return /^([A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z0-9_-]+)*)?$/.test(v);
}
