// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { Grant } from "./api";
import { roleText } from "./components/Access";
import { assignmentPermissions, updateRestrictions } from "./removals";

const operator: Grant = {
  id: "operator",
  organization_id: "o1",
  role: "operator",
  scope_type: "team",
  scope_id: "t1",
  user_id: null,
  username: null,
  group_id: "g1",
  group_name: "Operators",
  inherited: true,
};

describe("permission assignments", () => {
  it("shows remaining permissions from an inherited role and a local override", () => {
    const removal: Grant = {
      ...operator,
      id: "removal",
      scope_type: "template",
      scope_id: "t2",
      inherited: false,
      role: "removal",
      removes: ["run"],
    };
    expect(
      assignmentPermissions([removal, operator], operator, { type: "template" }),
    ).toMatchObject({
      direct: removal,
      canonical: removal,
      available: ["view", "run"],
      effective: ["view"],
      restricted: true,
    });
  });

  it("hides all permissions when View is removed from a direct role", () => {
    const direct: Grant = { ...operator, inherited: false, removes: ["view"] };
    expect(assignmentPermissions([direct], direct, { type: "team" }).effective).toEqual([]);
  });

  it("keeps an ancestor's restriction and honours Admin", () => {
    const ancestor: Grant = { ...operator, removes: ["run"] };
    const direct: Grant = { ...operator, id: "local", inherited: false, role: "editor" };
    expect(
      assignmentPermissions([direct, ancestor], direct, { type: "template" }).available,
    ).toEqual(["view", "edit"]);
    const admin: Grant = { ...operator, id: "admin", role: "admin" };
    expect(
      assignmentPermissions([direct, ancestor, admin], direct, { type: "template" }),
    ).toMatchObject({
      admin: true,
      restricted: false,
      effective: ["view", "run", "edit"],
    });
  });

  it("includes the default Use permission on organization-owned resources", () => {
    const direct: Grant = { ...operator, inherited: false, role: "viewer" };
    expect(
      assignmentPermissions([direct], direct, { type: "inventory", ownerTeam: null }).effective,
    ).toEqual(["view", "use"]);
  });

  it("saves choices as restrictions and preserves restrictions outside the editor", () => {
    expect(updateRestrictions(["test"], ["view", "run"], ["view"])).toEqual(["test", "run"]);
    expect(updateRestrictions(["run"], ["view", "run"], ["view", "run"])).toEqual([]);
    expect(updateRestrictions(["run"], ["view", "run"], [])).toEqual(["view"]);
    expect(updateRestrictions(["view"], ["view", "run"], ["view"])).toEqual(["run"]);
  });
});

describe("what a grant takes away", () => {
  it("names the role and what's gone", () => {
    expect(roleText({ role: "operator", removes: null })).toBe("Operator");
    expect(roleText({ role: "editor", removes: ["run", "edit"], scope_type: "template" })).toBe(
      "View",
    );
    expect(roleText({ role: "removal", removes: ["run"] })).toBe("Permission override");
    expect(roleText({ role: "removal", removes: ["view"] })).toBe("No permissions");
    expect(roleText({ role: "admin", removes: ["view"] })).toBe("Admin");
  });
});
