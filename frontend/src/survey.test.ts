// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The browser's survey logic against the API's cases (api/tests/survey_cases.json), so both agree.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import {
  answerByVariable,
  ConditionError,
  evaluate,
  launchSurvey,
  parseCondition,
  parseSurveyYaml,
  type Survey,
  truthy,
  walk,
} from "./survey";

// Read at run time: the file is the API's, outside the UI's build (and its container's context).
interface Cases {
  conditions: { when: string; values: Record<string, unknown>; result: boolean }[];
  invalid_conditions: string[];
  answers: { name: string; survey: unknown; cases: unknown[] }[];
}
const cases = JSON.parse(
  readFileSync(resolve(process.cwd(), "../api/tests/survey_cases.json"), "utf8"),
) as Cases;

/** What the API's check() makes of the cases' definitions, enough for these: the normal form's defaults. */
function normal(raw: Record<string, unknown>): Survey {
  const pages = (raw.pages ?? [{ questions: raw.questions }]) as Record<string, unknown>[];
  return {
    pages: pages.map((p, i) => ({
      title: (p.title as string) ?? `Page ${i + 1}`,
      description: null,
      when: (p.when as string) ?? null,
      questions: (p.questions as Record<string, unknown>[]).map((q) => ({
        variable: q.variable as string,
        label: q.variable as string,
        help: null,
        type: (q.type ?? "text") as Survey["pages"][0]["questions"][0]["type"],
        required: (q.required as boolean) ?? false,
        when: (q.when as string) ?? null,
        default: q.default ?? null,
        min: (q.min as number) ?? null,
        max: (q.max as number) ?? null,
        pattern: (q.pattern as string) ?? null,
        choices: q.choices
          ? (q.choices as unknown[]).map((c) =>
              typeof c === "object" && c !== null
                ? {
                    value: (c as { value: string }).value,
                    label: "",
                    when: (c as { when?: string }).when ?? null,
                  }
                : { value: c as string, label: "", when: null },
            )
          : null,
      })),
    })),
  };
}

describe("survey conditions", () => {
  for (const c of cases.conditions) {
    it(c.when, () => expect(truthy(evaluate(parseCondition(c.when), c.values))).toBe(c.result));
  }
  for (const src of cases.invalid_conditions) {
    it(`rejects ${JSON.stringify(src)}`, () =>
      expect(() => parseCondition(src)).toThrow(ConditionError));
  }
});

describe("survey answers", () => {
  for (const group of cases.answers) {
    it(group.name, () => {
      const survey = normal(group.survey as Record<string, unknown>);
      for (const c of group.cases as {
        answers: Record<string, unknown>;
        values?: object;
        secrets?: object;
        problems?: string[];
      }[]) {
        const w = answerByVariable(survey, c.answers);
        if (c.problems)
          expect(
            w.problems.map(([v]) => v),
            JSON.stringify(c),
          ).toEqual(c.problems);
        else
          expect([w.problems, w.values, w.secrets], JSON.stringify(c)).toEqual([
            [],
            c.values,
            c.secrets,
          ]);
      }
    });
  }

  it("forgets choices that are no longer shown", () => {
    const survey = normal(cases.answers[2]!.survey as Record<string, unknown>);
    const answers: Record<string, unknown> = { kind: "big", size: "s" };
    const w = walk(survey, (q) => answers[q.variable], true);
    expect([w.problems, w.values]).toEqual([[], { kind: "big", size: "l" }]);
  });
});

describe("survey YAML", () => {
  it("finds the line of a problem's path", () => {
    const y = parseSurveyYaml(
      "pages:\n  - title: A\n    questions:\n      - variable: a\n      - variable: b\n        when: x ==\n",
    );
    expect(y.error).toBeNull();
    expect(y.lineOf("pages[0].questions[1].when")).toBe(6);
    expect(y.lineOf("pages[0].questions[1].missing")).toBe(5);
    expect(y.lineOf("pages[0].title")).toBe(2);
  });
  it("reports syntax errors with their line", () => {
    expect(parseSurveyYaml("pages:\n  - title: A\n   bad: [\n").error?.line).toBeGreaterThan(1);
  });
});

describe("launchSurvey", () => {
  const q = (variable: string, type: "text" | "password") => ({
    variable,
    label: variable,
    help: null,
    type,
    required: true,
    when: null,
    default: null,
    min: null,
    max: null,
    pattern: null,
    choices: null,
  });
  const survey: Survey = {
    pages: [
      {
        title: "A",
        description: null,
        when: null,
        questions: [q("env", "text"), q("pw", "password")],
      },
    ],
  };
  const t = { survey, survey_enabled: true, survey_password_defaults: [] as string[] };

  it("asks nothing while the survey is off", () => {
    expect(launchSurvey({ ...t, survey_enabled: false })).toBeNull();
    expect(launchSurvey({ ...t, survey: null })).toBeNull();
    expect(launchSurvey(t)).toBe(survey);
  });

  it("leaves a password question with a default to its default when empty", () => {
    const asked = launchSurvey({ ...t, survey_password_defaults: ["pw"] });
    const [env, pw] = asked?.pages[0].questions ?? [];
    expect(env).toEqual(survey.pages[0].questions[0]);
    expect(pw).toMatchObject({ required: false, defaultSet: true });
    const w = walk(asked as Survey, (x) => (x.variable === "env" ? "dev" : undefined));
    expect(w.problems).toEqual([]);
    expect(w.secrets).toEqual({}); // left out: the API gives it the default
  });
});
