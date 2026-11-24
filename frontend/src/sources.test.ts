import { describe, expect, it } from "vitest";
import { sourceState, sourceTriggers } from "./sources";

describe("sourceState", () => {
  it("follows the last sync; a canceled one keeps the result before it", () => {
    expect(sourceState({ sync_status: null, synced_at: null })).toBe("never");
    expect(sourceState({ sync_status: "running", synced_at: null })).toBe("syncing");
    expect(sourceState({ sync_status: "pending", synced_at: "2026-11-24T10:00:00Z" })).toBe("syncing");
    expect(sourceState({ sync_status: "error", synced_at: "2026-11-24T10:00:00Z" })).toBe("failed");
    expect(sourceState({ sync_status: "canceled", synced_at: "2026-11-24T10:00:00Z" })).toBe("synced");
    expect(sourceState({ sync_status: "canceled", synced_at: null })).toBe("never");
  });
});

describe("sourceTriggers", () => {
  it("names what syncs it besides users", () => {
    expect(sourceTriggers({ sync_after_project: false, update_on_launch: false, update_cache_seconds: 0 })).toEqual([]);
    expect(sourceTriggers({ sync_after_project: true, update_on_launch: true, update_cache_seconds: 600 }))
      .toEqual(["after the project", "on launch (600 s cache)"]);
    expect(sourceTriggers({ sync_after_project: false, update_on_launch: true, update_cache_seconds: 0 })).toEqual(["on launch"]);
  });
});
