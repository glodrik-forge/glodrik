// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { names, rollingUpdate, type VersionHost } from "./rollingUpdate";

const host = (
  name: string,
  version: string,
  kind: "api" | "worker" = "api",
  online = true,
): VersionHost => ({
  kind,
  name,
  version,
  online,
  seen_at: "2026-12-23T10:00:00Z",
});

describe("a rolling update", () => {
  it("is none while every host runs the same release", () => {
    expect(rollingUpdate([host("g1", "0.2.4"), host("g1", "0.2.4rc1", "worker")])).toBeNull();
  });

  it("names the hosts by release, newest first, and those behind", () => {
    const update = rollingUpdate([
      host("g3", "0.2.3"),
      host("g1", "0.2.10"),
      host("g2", "0.2.10"),
      host("g3", "0.2.3", "worker"),
      host("g1", "0.2.10.dev2+gabc", "worker"),
    ]);
    expect(update?.releases).toEqual([
      { release: "0.2.10", names: ["g1", "g2"] },
      { release: "0.2.3", names: ["g3"] },
    ]);
    expect(update?.newest).toBe("0.2.10");
    expect(update?.behind).toEqual(["g3"]);
    expect(update?.forgettable).toEqual([]);
  });

  it("offers to forget offline API hosts behind", () => {
    const gone = host("g3", "0.2.3", "api", false);
    const update = rollingUpdate([host("g1", "0.2.4"), gone, host("g4", "0.2.4", "api", false)]);
    expect(update?.forgettable).toEqual([gone]);
  });
});

describe("names", () => {
  it("lists them in a sentence", () => {
    expect(names(["a"])).toBe("a");
    expect(names(["a", "b"])).toBe("a and b");
    expect(names(["a", "b", "c"])).toBe("a, b and c");
  });
});
