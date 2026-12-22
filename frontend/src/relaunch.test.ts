// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { JobHost } from "./api";
import { failedHosts, hostList } from "./relaunch";

function host(name: string, counts: Partial<JobHost> = {}): JobHost {
  return {
    host: name,
    ok: 0,
    changed: 0,
    failed: 0,
    ignored: 0,
    unreachable: 0,
    skipped: 0,
    rescued: 0,
    started_at: null,
    finished_at: null,
    duration: null,
    ...counts,
  };
}

describe("failedHosts", () => {
  it("takes the failed and the unreachable ones, by name", () => {
    const hosts = [
      host("web3", { failed: 1 }),
      host("web1", { ok: 2 }),
      host("db1", { unreachable: 1 }),
      host("web2", { ok: 1, rescued: 1, ignored: 1 }),
    ];
    expect(failedHosts(hosts)).toEqual(["db1", "web3"]);
    expect(failedHosts([host("web1", { ok: 1 })])).toEqual([]);
  });
});

describe("hostList", () => {
  it("names a few and counts the rest", () => {
    expect(hostList(["a"])).toBe("a");
    expect(hostList(["a", "b", "c"])).toBe("a, b, c");
    expect(hostList(["a", "b", "c", "d", "e"])).toBe("a, b, c and 2 more");
  });
});
