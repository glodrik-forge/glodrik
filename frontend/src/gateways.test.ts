// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { Gateway } from "./api";
import {
  choosableGateways,
  GATEWAY_ADDRESS,
  gatewayOption,
  gatewaysUrl,
  validPort,
} from "./gateways";

const gw = (over: Partial<Gateway> = {}): Gateway => ({
  id: "g1",
  name: "dmz",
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
      label: "dmz: gw.example.com (Acme)",
    });
  });
});
