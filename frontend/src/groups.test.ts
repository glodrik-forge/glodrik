// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { Group } from "./api";
import { groupAncestors, groupHosts, hostGroups } from "./groups";

const g = (name: string, o: Partial<Group> = {}): Group => ({
  id: name,
  name,
  hosts: [],
  children: [],
  vars: {},
  priority: null,
  credential_id: null,
  gateway_id: null,
  sourced_credential: null,
  sourced_gateway: null,
  manual: true,
  sources: [],
  sourced_hosts: [],
  sourced_children: [],
  ...o,
});
const names = (xs: ReturnType<typeof hostGroups>) => xs.map((x) => x.group.name);

describe("hostGroups", () => {
  it("orders by name at the same level without priorities", () => {
    expect(
      names(hostGroups("a", [g("loc_vienna", { hosts: ["a"] }), g("dns", { hosts: ["a"] })])),
    ).toEqual(["dns", "loc_vienna"]);
  });

  it("puts the higher priority later, so it wins", () => {
    const xs = hostGroups("a", [
      g("loc_vienna", { hosts: ["a"] }),
      g("dns", { hosts: ["a"], priority: 10 }),
    ]);
    expect(names(xs)).toEqual(["loc_vienna", "dns"]);
    expect(xs.map((x) => x.priority)).toEqual([1, 10]);
  });

  it("puts priority 0 before the default", () => {
    expect(
      names(hostGroups("a", [g("aaa", { hosts: ["a"] }), g("zzz", { hosts: ["a"], priority: 0 })])),
    ).toEqual(["zzz", "aaa"]);
  });

  it("adds parents through child groups, before the children whatever their priority", () => {
    const xs = hostGroups("a", [
      g("web", { hosts: ["a"] }),
      g("prod", { children: ["web"], priority: 99 }),
      g("other", { hosts: ["b"] }),
    ]);
    expect(names(xs)).toEqual(["prod", "web"]);
    expect(xs.map((x) => [x.depth, x.via])).toEqual([
      [1, "web"],
      [2, undefined],
    ]);
  });

  it("takes the deepest path for a group's level", () => {
    const xs = hostGroups("a", [
      g("a1", { children: ["b1"] }),
      g("b1", { children: ["c"] }),
      g("c", { hosts: ["a"] }),
      g("top", { children: ["c"] }),
    ]);
    expect(xs.map((x) => [x.group.name, x.depth])).toEqual([
      ["a1", 1],
      ["top", 1],
      ["b1", 2],
      ["c", 3],
    ]);
  });
});

describe("groupAncestors and groupHosts", () => {
  const all = [
    g("site", { children: ["web"] }),
    g("web", { hosts: ["a"], children: ["nginx"] }),
    g("nginx", { hosts: ["b", "a"] }),
    g("other", { hosts: ["c"] }),
  ];

  it("lists a group's parents at any depth, in Ansible's order", () => {
    const xs = groupAncestors("nginx", all);
    expect(names(xs)).toEqual(["site", "web"]);
    expect(xs.map((x) => x.via)).toEqual(["web", undefined]);
  });

  it("lists its own hosts first, then its child groups' through the child of its own", () => {
    expect(groupHosts(all[0]!, all)).toEqual([
      { name: "a", via: "web" },
      { name: "b", via: "web" },
    ]);
    expect(groupHosts(all[1]!, all)).toEqual([
      { name: "a", via: undefined },
      { name: "b", via: "nginx" },
    ]);
  });
});
