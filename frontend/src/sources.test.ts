// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import {
  hostState,
  inventorySyncState,
  inventoryType,
  lastSyncStarted,
  originOf,
  sourceState,
  sourceTriggers,
  validEnabledVar,
} from "./sources";

describe("sourceState", () => {
  it("follows the last sync; a canceled one keeps the result before it", () => {
    expect(sourceState({ sync_status: null, synced_at: null })).toBe("never");
    expect(sourceState({ sync_status: "running", synced_at: null })).toBe("syncing");
    expect(sourceState({ sync_status: "pending", synced_at: "2026-11-24T10:00:00Z" })).toBe(
      "syncing",
    );
    expect(sourceState({ sync_status: "error", synced_at: "2026-11-24T10:00:00Z" })).toBe("failed");
    expect(sourceState({ sync_status: "canceled", synced_at: "2026-11-24T10:00:00Z" })).toBe(
      "synced",
    );
    expect(sourceState({ sync_status: "canceled", synced_at: null })).toBe("never");
  });
});

describe("sourceTriggers", () => {
  it("names what syncs it besides users", () => {
    expect(
      sourceTriggers({
        sync_after_project: false,
        update_on_launch: false,
        update_cache_seconds: 0,
      }),
    ).toEqual([]);
    expect(
      sourceTriggers({
        sync_after_project: true,
        update_on_launch: true,
        update_cache_seconds: 600,
      }),
    ).toEqual(["after the project", "on launch (600 s cache)"]);
    expect(
      sourceTriggers({
        sync_after_project: false,
        update_on_launch: true,
        update_cache_seconds: 0,
      }),
    ).toEqual(["on launch"]);
  });
});

describe("inventories", () => {
  const src = (
    sync_status: string | null,
    synced_at: string | null = null,
    sync_started_at: string | null = null,
  ) =>
    ({
      id: "x",
      name: "x",
      sync_status,
      sync_error: null,
      sync_job_id: null,
      synced_at,
      sync_started_at,
    }) as never;
  it("have a type from their sources and direct hosts", () => {
    expect(inventoryType({ sources: [], manual_host_count: 3 })).toBe("manual");
    expect(inventoryType({ sources: [src("successful", "t")], manual_host_count: 0 })).toBe(
      "sourced",
    );
    expect(inventoryType({ sources: [src("successful", "t")], manual_host_count: 2 })).toBe(
      "mixed",
    );
  });
  it("show their sources' worst state and latest sync", () => {
    expect(inventorySyncState({ sources: [] })).toBe("none");
    expect(inventorySyncState({ sources: [src("successful", "t"), src("failed", "t")] })).toBe(
      "failed",
    );
    expect(inventorySyncState({ sources: [src("failed", "t"), src("running")] })).toBe("syncing");
    expect(inventorySyncState({ sources: [src("successful", "t"), src(null)] })).toBe("never");
    expect(inventorySyncState({ sources: [src("successful", "t")] })).toBe("synced");
    expect(
      lastSyncStarted({
        sources: [
          src("successful", "2026-11-23T10:00:00Z", "2026-11-23T09:59:00Z"),
          src("failed", null, "2026-11-24T08:00:00Z"),
        ],
      }),
    ).toBe("2026-11-24T08:00:00Z");
    expect(lastSyncStarted({ sources: [src(null)] })).toBeNull();
  });
});

describe("originOf", () => {
  it("is direct without sources, from sources or both with them", () => {
    expect(originOf({ manual: true, sources: [] })).toBe("direct");
    expect(originOf({ manual: false, sources: [{ id: "s", name: "netbox" }] })).toBe("sourced");
    expect(originOf({ manual: true, sources: [{ id: "s", name: "netbox" }] })).toBe("both");
  });
});

describe("hostState", () => {
  const ref = { id: "s", name: "vms" };
  it("is on, switched off by hand, or disabled by a source", () => {
    expect(hostState({ enabled: true, disabled_by: [] })).toBe("on");
    expect(hostState({ enabled: false, disabled_by: [ref] })).toBe("off");
    expect(hostState({ enabled: true, disabled_by: [ref] })).toBe("source");
  });
});

describe("validEnabledVar", () => {
  it("takes a variable with dotted keys, or nothing", () => {
    expect(["", "status", "runtime.powerState", "power.state-1"].every(validEnabledVar)).toBe(true);
    expect(["a b", "1x", "status.", ".x", "a..b"].some(validEnabledVar)).toBe(false);
  });
});
