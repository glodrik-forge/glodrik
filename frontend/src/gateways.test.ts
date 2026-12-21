// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { Gateway } from "./api";
import {
  choosableGateways,
  choosableMembers,
  GATEWAY_ADDRESS,
  gatewayDepth,
  gatewayOption,
  gatewaysUrl,
  gatewayTarget,
  groupMembers,
  groupsOf,
  reachedFrom,
  validPort,
} from "./gateways";

const gw = (over: Partial<Gateway> = {}): Gateway => ({
  id: "g1",
  name: "dmz",
  kind: "gateway",
  member_ids: [],
  address: "gw.example.com",
  port: 2222,
  via_id: null,
  organization_id: "o",
  team_id: null,
  access: ["use"],
  ...over,
});

describe("gateways", () => {
  it("checks addresses and ports as the API does", () => {
    for (const a of ["gw.example.com", "192.0.2.10", "2001:db8::1", "gw_1"]) {
      expect(GATEWAY_ADDRESS.test(a)).toBe(true);
    }
    for (const a of ["", "gw example", "gw/1", "a".repeat(254)]) {
      expect(GATEWAY_ADDRESS.test(a)).toBe(false);
    }
    expect(["1", "2222", "65535", " 22 "].map(validPort)).toEqual([true, true, true, true]);
    expect(["", "0", "65536", "22.5", "-1", "x"].map(validPort)).toEqual(Array(6).fill(false));
  });

  it("links to the topology's Gateways tab, with the gateway chosen", () => {
    expect(gatewaysUrl()).toBe("/topology?tab=gateways");
    expect(gatewaysUrl("g1")).toBe("/topology?tab=gateways&component=gateway%3Ag1");
  });

  it("offers what the user may use and the owner may refer to, the current one always, never itself", () => {
    const org = gw({ id: "org" });
    const mine = gw({ id: "mine", team_id: "t1" });
    const other = gw({ id: "other", team_id: "t2" });
    const shared = gw({ id: "shared", team_id: "t2", shared_team_ids: ["t1"] });
    const noUse = gw({ id: "nouse", access: [] });
    const all = [org, mine, other, shared, noUse];
    const ids = (l: Gateway[]) => l.map((g) => g.id);
    expect(ids(choosableGateways(all, "t1"))).toEqual(["org", "mine", "shared"]);
    expect(ids(choosableGateways(all, null))).toEqual(["org"]);
    expect(ids(choosableGateways(all, "t1", "nouse", "mine"))).toEqual(["org", "shared", "nouse"]);
  });

  it("names a choice by name, address and owner", () => {
    expect(gatewayOption(gw(), () => "Acme")).toEqual({
      value: "g1",
      label: "dmz: gw.example.com",
      badge: "Acme",
    });
  });

  it("offers gateways as members of a group, never groups, the current ones always", () => {
    const a = gw({ id: "a" });
    const pool = gw({ id: "pool", kind: "group", address: null, port: null, member_ids: ["a"] });
    const noUse = gw({ id: "nouse", access: [] });
    const ids = (l: Gateway[]) => l.map((g) => g.id);
    expect(ids(choosableMembers([a, pool, noUse], null, []))).toEqual(["a"]);
    expect(ids(choosableMembers([a, pool, noUse], null, ["nouse"]))).toEqual(["a", "nouse"]);
  });

  it("names a group by its size", () => {
    const pool = gw({ kind: "group", address: null, port: null, member_ids: ["a", "b"] });
    expect(gatewayTarget(pool)).toBe("group of 2 gateways");
    expect(gatewayTarget({ ...pool, member_ids: ["a"] })).toBe("group of 1 gateway");
    expect(gatewayTarget(gw())).toBe("gw.example.com:2222");
    expect(gatewayOption({ ...pool, name: "pool" }, () => "Acme").label).toBe(
      "pool: group of 2 gateways",
    );
  });

  it("places gateways on the map: groups as deep as their members, through a group one further", () => {
    const all = [
      { id: "a", name: "a", via_id: null },
      { id: "b", name: "b", via_id: "a" },
      { id: "pool", name: "pool", kind: "group" as const, via_id: null, member_ids: ["a", "b"] },
      { id: "inner", name: "inner", via_id: "pool" },
    ];
    const depth = (id: string) => gatewayDepth(all.find((g) => g.id === id)!, all);
    expect(["a", "b", "pool", "inner"].map(depth)).toEqual([0, 1, 1, 2]);
    expect(reachedFrom(all[3]!, all)).toEqual(["a", "b"]);
    expect(reachedFrom(all[1]!, all)).toEqual(["a"]);
    expect(reachedFrom(all[0]!, all)).toEqual([]);
    expect(groupsOf(all[0]!, all).map((g) => g.id)).toEqual(["pool"]);
  });

  it("counts a group's reachable members of those checked", () => {
    const all = [
      { id: "a", name: "a", via_id: null, status: "ok" },
      { id: "b", name: "b", via_id: null, status: "down" },
      { id: "c", name: "c", via_id: null, status: "off" },
    ];
    const pool = {
      id: "p",
      name: "p",
      kind: "group" as const,
      via_id: null,
      member_ids: ["a", "b", "c", "x"],
    };
    const got = groupMembers(pool, all);
    expect([got.up, got.checked]).toEqual([1, 2]);
    expect(got.members.map((m) => m.name)).toEqual(["a", "b", "c", "one you can't see"]);
  });
});
