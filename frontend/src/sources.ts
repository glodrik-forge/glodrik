import { FINISHED, type InventorySource } from "./api";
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
export function sourceTriggers(src: Pick<InventorySource, "sync_after_project" | "update_on_launch" | "update_cache_seconds">): string[] {
  const out: string[] = [];
  if (src.sync_after_project) out.push("after the project");
  if (src.update_on_launch) {
    out.push(src.update_cache_seconds ? `on launch (${src.update_cache_seconds} s cache)` : "on launch");
  }
  return out;
}
