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
  timeout_seconds: 0,
  job_tags: "web",
  skip_tags: "",
  check_mode: false,
  diff_mode: false,
  verbosity: 0,
  forks: 0,
  start_at_task: "",
  force_handlers: false,
  become: false,
} as unknown as Template;

const withOptions = {
  ...template,
  prompts: ["job_tags", "check_mode", "timeout", "forks"],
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
  it("sends the prompted run options and timeout", () => {
    const v = {
      ...promptValues(withOptions),
      job_tags: ["web", "db"],
      check_mode: true,
      timeout: "60",
    };
    expect(promptBody(withOptions, v).choices).toEqual({
      job_tags: "web,db",
      check_mode: true,
      timeout_seconds: 60,
      forks: 0,
    });
    // A schedule: only what differs from the template's.
    expect(
      promptBody(withOptions, { ...promptValues(withOptions), check_mode: true }, true).choices,
    ).toEqual({
      check_mode: true,
    });
  });
  it("refuses a timeout or forks the API wouldn't take", () => {
    const v = promptValues(withOptions);
    expect(promptProblem(withOptions, v)).toBeNull();
    expect(promptProblem(withOptions, { ...v, timeout: "1.5" })).toMatch(/Timeout/);
    expect(promptProblem(withOptions, { ...v, forks: "1001" })).toMatch(/Forks/);
  });
});
