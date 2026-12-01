// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { Group } from "./api";
import { hostGroups } from "./groups";
import { hostVars, merged } from "./hostvars";

const g = (name: string, o: Partial<Group> = {}): Group => ({
  id: name, name, hosts: [], children: [], vars: {}, priority: null, credential_id: null, gateway_id: null,
  manual: true, sources: [], sourced_hosts: [], sourced_children: [], ...o,
});

describe("hostVars", () => {
  const groups = hostGroups("web1", [
    g("loc_vienna", { hosts: ["web1"], vars: { dns_server: "vienna-dns", site: "vienna" } }),
    g("dns_role", { hosts: ["web1"], priority: 10, vars: { dns_server: "main-dns" } }),
    g("linux", { children: ["loc_vienna"], vars: { site: "parent", pkgs: ["a", "b"] } }),
  ]);

  it("layers inventory, groups in Ansible's order, then the host", () => {
    const vars = hostVars({ ntp: "pool", site: "all" }, groups, { ntp: "own" });
    expect(vars.map((v) => [v.name, v.value, v.from.kind === "group" ? v.from.name : v.from.kind])).toEqual([
      ["dns_server", "vienna-dns", "loc_vienna"], // a level deeper than dns_role (child of linux)
      ["ntp", "own", "host"],
      ["pkgs", ["a", "b"], "linux"],
      ["site", "vienna", "loc_vienna"],
    ]);
    const site = vars.find((v) => v.name === "site")!;
    expect(site.overridden.map((o) => o.value)).toEqual(["parent", "all"]);
  });

  it("replaces values whole, as Ansible's default hash_behaviour does", () => {
    const vars = hostVars({ cfg: { a: 1, b: 2 } }, [], { cfg: { a: 3 } });
    expect(merged(vars)).toEqual({ cfg: { a: 3 } });
  });

  it("is empty without variables", () => {
    expect(hostVars({}, [], {})).toEqual([]);
  });
});
