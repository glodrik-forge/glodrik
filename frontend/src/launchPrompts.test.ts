// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { Template } from "./api";
import { promptBody, promptProblem, promptValues } from "./components/LaunchPrompts";

const template = {
  inventory_id: "inv",
  credential_id: null,
  vault_credential_ids: ["v1"],
  application_credential_ids: [],
  execution_environment_id: null,
  effective_execution_environment_id: "ee",
  branch: null,
  limit: "all",
  extra_vars: { a: 1 },
  prompts: ["inventory", "limit", "extra_vars"],
} as unknown as Template;

describe("prompt on launch", () => {
  it("starts from the template's settings", () => {
    const v = promptValues(template);
    expect([v.inventory_id, v.limit, v.extra_vars]).toEqual(["inv", "all", ""]);
    expect(promptBody(template, v)).toEqual({
      choices: { inventory_id: "inv" },
      limit: "all",
      extra_vars: {},
    });
  });
  it("sends only the prompted fields", () => {
    const v = { ...promptValues(template), execution_environment_id: "other", limit: " web " };
    expect(promptBody(template, v).choices).toEqual({ inventory_id: "inv" });
    expect(promptBody(template, v).limit).toBe("web");
  });
  it("gives a schedule only what differs from the template's", () => {
    const v = { ...promptValues(template), inventory_id: "inv2" };
    expect(promptBody(template, v, true)).toEqual({
      choices: { inventory_id: "inv2" },
      limit: undefined,
      extra_vars: {},
    });
  });
  it("refuses an empty limit and unreadable extra variables", () => {
    expect(promptProblem(template, { ...promptValues(template), limit: " " })).toMatch(/all/);
    expect(promptProblem(template, { ...promptValues(template), extra_vars: "a: [" })).toMatch(
      /Extra variables/,
    );
    expect(promptProblem(template, promptValues(template))).toBeNull();
  });
});
