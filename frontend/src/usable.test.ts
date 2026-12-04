// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { usableBy } from "./api";
import { whyNot } from "./owners";

// The same rule as the API's (references.py): what an object may refer to, by its owner.
describe("usableBy", () => {
  const orgs = { team_id: null };
  const labs = { team_id: "lab" };
  const shared = { team_id: "lab", shared_team_ids: ["linux"] };
  it("offers the organization's objects to everyone", () => {
    expect(usableBy(orgs, "linux")).toBe(true);
    expect(usableBy(orgs, null)).toBe(true);
  });
  it("offers a team's objects to the team and the teams it's shared with", () => {
    expect(usableBy(labs, "lab")).toBe(true);
    expect(usableBy(labs, "linux")).toBe(false);
    expect(usableBy(shared, "linux")).toBe(true);
  });
  it("offers nothing of a team to the organization's own objects", () => {
    expect(usableBy(shared, null)).toBe(false);
  });
  it("leaves nothing out while no owner is chosen", () => {
    expect(usableBy(labs, undefined)).toBe(true);
  });
});

// Menus show what the owner may not use greyed out, with this reason.
describe("whyNot", () => {
  const labs = { team_id: "lab" };
  it("needs no reason for what the owner may use", () => {
    expect(whyNot({ team_id: null }, null)).toBeUndefined();
    expect(whyNot(labs, "lab")).toBeUndefined();
    expect(whyNot(labs, undefined)).toBeUndefined();
  });
  it("names the whole organization or the team", () => {
    expect(whyNot(labs, null)).toBe("Not shared with whole organization");
    expect(whyNot(labs, "linux", () => "Linux")).toBe("Not shared with team Linux");
  });
});
