// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { Template } from "./api";
import { limitFor, runCommandsChoices, type Target } from "./runCommands";

const template = (id: string, team: string, more: Partial<Template> = {}) =>
  ({ id, team_id: team, built_in: "run_commands", access: ["view", "run"], ...more }) as Template;
const inventory = (id: string, team: string | null, more: Partial<Target> = {}): Target => ({
  id,
  name: id,
  organization_id: "o1",
  team_id: team,
  access: ["view", "run"],
  ...more,
});
const orgs: Record<string, string> = { linux: "o1", network: "o1", other: "o2" };
const choices = (templates: Template[], inventories: Target[]) =>
  runCommandsChoices(
    templates,
    inventories,
    (t) => orgs[t],
    (t) => t,
    "o1",
  ).map((t) => t.id);

describe("runCommandsChoices", () => {
  const linux = template("tl", "linux");
  const network = template("tn", "network");
  const other = template("to", "other");

  it("offers the team's own for its inventory", () => {
    expect(choices([network, linux, other], [inventory("i", "linux")])).toEqual(["tl"]);
  });

  it("offers every team of the organization for the organization's, its own first", () => {
    expect(choices([network, linux, other], [inventory("i", null)])).toEqual(["tl", "tn"]);
    expect(
      choices([network, linux], [inventory("a", "network", { shared_team_ids: ["linux"] })]),
    ).toEqual(["tn", "tl"]);
  });

  it("needs run on the template and run or use on every inventory", () => {
    expect(
      choices([template("tl", "linux", { access: ["view"] })], [inventory("i", "linux")]),
    ).toEqual([]);
    expect(choices([linux], [inventory("i", "linux", { access: ["view"] })])).toEqual([]);
    expect(choices([linux], [inventory("i", null, { access: ["view", "use"] })])).toEqual(["tl"]);
    expect(choices([linux], [inventory("a", "linux"), inventory("b", "network")])).toEqual([]);
    expect(
      choices([linux, template("x", "linux", { built_in: null })], [inventory("i", "linux")]),
    ).toEqual(["tl"]);
  });

  it("offers every one it may run when the inventory is chosen in the launch", () => {
    expect(
      choices([network, linux, other, template("x", "linux", { access: ["view"] })], []),
    ).toEqual(["tl", "tn"]);
  });
});

describe("limitFor", () => {
  it("joins names, all without any", () => {
    expect(limitFor(["web1", "db"])).toBe("web1:db");
    expect(limitFor([])).toBe("all");
  });
});
