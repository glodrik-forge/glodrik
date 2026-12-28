// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { Template } from "./api";
import { promptValues } from "./components/LaunchPrompts";
import { launchSurvey } from "./survey";
import { templateDraft } from "./templateDraft";

const input = {
  inventory_id: "inv2",
  execution_environment_id: null,
  limit: "web",
  prompts: ["limit"],
} as unknown as Parameters<typeof templateDraft>[0];
const survey = { pages: [{ title: "Region", questions: [] }] };
const saved = {
  id: "t",
  inventory_id: "inv",
  limit: "all",
  prompts: [],
  effective_execution_environment_id: "old",
  survey,
  survey_enabled: true,
  survey_password_defaults: [],
} as unknown as Template;

describe("the template as the form would save it", () => {
  it("has the form's values over the saved ones, and the saved survey", () => {
    const t = templateDraft(input, "ee", saved);
    expect([t.id, t.inventory_id, t.limit, t.prompts]).toEqual(["t", "inv2", "web", ["limit"]]);
    expect(launchSurvey(t)).toEqual(survey);
    expect(
      launchSurvey(templateDraft(input, "ee", { ...saved, survey_enabled: false })),
    ).toBeNull();
  });
  it("starts the prompts of a new one from the form, with the environment it would run in", () => {
    const t = templateDraft({ ...input, job_tags: "", skip_tags: "" }, "ee");
    expect(launchSurvey(t)).toBeNull();
    expect(promptValues(t).limit).toBe("web");
    expect(promptValues(t).execution_environment_id).toBe("ee");
  });
});
