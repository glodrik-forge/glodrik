// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { conditionVariables, type SurveyPage, type SurveyQuestion } from "./survey";
import {
  surveyConnections,
  surveyContinuations,
  surveyExhaustive,
  surveyOtherwise,
  surveyOverview,
  surveyQuestionGroups,
} from "./surveyOverview";

const question = (variable: string, overrides: Partial<SurveyQuestion> = {}): SurveyQuestion => ({
  variable,
  label: variable,
  type: "text",
  default: null,
  help: null,
  min: null,
  max: null,
  pattern: null,
  when: null,
  required: false,
  choices: null,
  ...overrides,
});
const section = (
  title: string,
  questions: SurveyQuestion[],
  when: string | null = null,
): SurveyPage => ({ title, description: null, questions, when });

describe("survey overview", () => {
  it("reads actual references, including defined tests, without treating literals as variables", () => {
    expect(
      conditionVariables('platform in ["aws", backup] and (platform is defined or not enabled)'),
    ).toEqual(["platform", "backup", "enabled"]);
  });

  it("groups sibling branches in order and reports affected sections, questions and choices", () => {
    const model = surveyOverview({
      pages: [
        section("Platform", [question("platform")]),
        section(
          "AWS",
          [
            question("region"),
            question("size", {
              type: "choice",
              when: 'region != "restricted"',
              choices: [{ value: "small", label: "Small", when: "region is defined" }],
            }),
          ],
          'platform == "aws"',
        ),
        section("VMware", [question("size")], 'platform == "vmware"'),
        section("Access", [question("secret", { type: "password" })]),
      ],
    });
    expect(model.rows.map((row) => row.map(({ title }) => title))).toEqual([
      ["Platform"],
      ["AWS", "VMware"],
      ["Access"],
    ]);
    expect(model.controls.get("0.0")?.map(({ target, label }) => [target, label])).toEqual([
      ["1.0", "AWS"],
      ["2.0", "VMware"],
    ]);
    expect(model.controls.get("1.0")?.map(({ kind, target }) => [kind, target])).toEqual([
      ["question", "1.1"],
      ["choice", "1.1"],
    ]);
    expect(model.questions[2]?.visibility.map(({ kind }) => kind)).toEqual(["section", "question"]);
    expect(model.questions.at(-1)?.visibility).toEqual([]);
  });

  it("keeps alternative questions distinct and only links earlier non-secret answers", () => {
    const model = surveyOverview({
      pages: [
        section("First", [question("size"), question("secret", { type: "password" })]),
        section("Second", [question("size")]),
        section("Last", [question("after", { when: "size and secret is defined" })]),
      ],
    });
    expect(model.questions[3]?.visibility[0]?.sources.map(({ id }) => id)).toEqual(["0.0", "1.0"]);
    expect(model.controls.has("0.1")).toBe(false);
  });

  it("groups consecutive questions with a shared condition and keeps each question in wizard order", () => {
    const when = 'addressing == "static"';
    const model = surveyOverview({
      pages: [
        section("Network", [
          question("addressing"),
          question("address", { when }),
          question("prefix", { when }),
          question("network_name"),
          question("gateway", { when }),
          question("dns", { when: "gateway is defined" }),
        ]),
      ],
    });
    const groups = surveyQuestionGroups(model.questions);
    expect(
      groups.map(({ questions }) => questions.map(({ question }) => question.variable)),
    ).toEqual([["addressing"], ["address", "prefix"], ["network_name"], ["gateway"], ["dns"]]);
    expect(groups[1]?.rule?.sources.map(({ id }) => id)).toEqual(["0.0"]);
  });

  it("keeps identical conditions apart if their possible sources change", () => {
    const model = surveyOverview({
      pages: [
        section("Sizing", [
          question("large"),
          question("large", { when: "not large" }),
          question("cpu", { when: "not large" }),
        ]),
      ],
    });
    expect(surveyQuestionGroups(model.questions).map(({ questions }) => questions.length)).toEqual([
      1, 1, 1,
    ]);
  });

  it("merges three provider branches into one arrow and continues through always-visible sections", () => {
    const model = surveyOverview({
      pages: [
        section("Platform", [question("platform")]),
        section("AWS", [question("region")], 'platform == "aws"'),
        section("Azure", [question("location")], 'platform == "azure"'),
        section("VMware", [question("cores")], 'platform == "vmware"'),
        section("Storage", [question("disk_size")]),
        section("Access", [question("password", { type: "password" })]),
      ],
    });
    const bounds = new Map([
      [0, { left: 100, right: 300, top: 20, bottom: 80 }],
      [1, { left: 20, right: 120, top: 150, bottom: 210 }],
      [2, { left: 150, right: 250, top: 150, bottom: 210 }],
      [3, { left: 280, right: 380, top: 150, bottom: 210 }],
      [4, { left: 20, right: 380, top: 238, bottom: 290 }],
      [5, { left: 20, right: 380, top: 310, bottom: 370 }],
    ]);
    const line = surveyConnections(model.sections, bounds);
    expect(line.map((path) => path.at(-1))).toEqual([
      { x: 70, y: 142 },
      { x: 200, y: 142 },
      { x: 330, y: 142 },
    ]);
    expect(surveyContinuations(model.rows, bounds)).toEqual([
      {
        paths: [
          [
            { x: 70, y: 210 },
            { x: 70, y: 220 },
          ],
          [
            { x: 200, y: 210 },
            { x: 200, y: 220 },
          ],
          [
            { x: 330, y: 210 },
            { x: 330, y: 220 },
          ],
          [
            { x: 70, y: 220 },
            { x: 330, y: 220 },
          ],
          [
            { x: 200, y: 220 },
            { x: 200, y: 230 },
          ],
        ],
        arrow: { x: 200, y: 230 },
      },
      {
        paths: [
          [
            { x: 200, y: 290 },
            { x: 200, y: 302 },
          ],
        ],
        arrow: { x: 200, y: 302 },
      },
    ]);
  });

  it("takes a side lane when a later section would otherwise be connected through an intermediate card", () => {
    const model = surveyOverview({
      pages: [
        section("Platform", [question("platform")]),
        section("Access", [question("password", { type: "password" })]),
        section("AWS", [question("region")], 'platform == "aws"'),
      ],
    });
    const bounds = new Map([
      [0, { left: 100, right: 300, top: 20, bottom: 80 }],
      [1, { left: 28, right: 372, top: 100, bottom: 180 }],
      [2, { left: 28, right: 372, top: 250, bottom: 320 }],
    ]);
    const [route] = surveyConnections(model.sections, bounds);
    expect(route).toHaveLength(6);
    expect(route?.[2]?.x).toBeLessThan(28);
    expect(route?.[3]?.x).toBe(route?.[2]?.x);
  });

  it("puts sections side by side only when no two of them can be shown together", () => {
    const platform = question("platform");
    const model = surveyOverview({
      pages: [
        section("Platform", [platform]),
        section("AWS", [question("a")], 'platform == "aws"'),
        section("Cloud", [question("c")], 'platform in ["azure", "gcp"]'),
        section("Not VMware", [question("n")], 'platform != "vmware"'),
        section("Also AWS", [question("x")], 'platform == "aws"'),
        section("Again AWS", [question("y")], 'platform in ["aws"]'),
      ],
    });
    expect(model.rows.map((row) => row.map(({ title }) => title))).toEqual([
      ["Platform"],
      ["AWS", "Cloud"],
      ["Not VMware"],
      ["Also AWS"],
      ["Again AWS"],
    ]);
  });

  const branches = (choice: Partial<SurveyQuestion>, ...when: string[]) =>
    surveyOverview({
      pages: [
        section("Platform", [
          question("platform", {
            type: "choice",
            required: true,
            choices: ["aws", "vmware"].map((value) => ({ value, label: value, when: null })),
            ...choice,
          }),
        ]),
        ...when.map((condition, index) =>
          section(`Branch ${index}`, [question(`q${index}`)], condition),
        ),
        section("Storage", [question("disk")]),
      ],
    });

  it("knows when branches always show one of them, and otherwise routes past them", () => {
    expect(
      surveyExhaustive(branches({}, 'platform == "aws"', 'platform == "vmware"').rows[1]!),
    ).toBe(true);
    expect(surveyExhaustive(branches({}, 'platform in ["aws", "vmware"]').rows[1]!)).toBe(true);
    expect(surveyExhaustive(branches({}, 'platform == "aws"').rows[1]!)).toBe(false);
    expect(
      surveyExhaustive(
        branches({ required: false }, 'platform == "aws"', 'platform == "vmware"').rows[1]!,
      ),
    ).toBe(false);
    expect(
      surveyExhaustive(
        branches({ when: "ready" }, 'platform == "aws"', 'platform == "vmware"').rows[1]!,
      ),
    ).toBe(false);
    expect(
      surveyExhaustive(
        branches({ type: "multichoice" }, 'platform == "aws"', 'platform == "vmware"').rows[1]!,
      ),
    ).toBe(false);

    const bounds = new Map([
      [0, { left: 100, right: 300, top: 20, bottom: 80 }],
      [1, { left: 20, right: 180, top: 150, bottom: 210 }],
      [2, { left: 100, right: 300, top: 240, bottom: 300 }],
    ]);
    expect(
      surveyOtherwise(
        branches({}, 'platform == "aws"', 'platform == "vmware"').rows,
        new Map([
          ...bounds,
          [2, { left: 220, right: 380, top: 150, bottom: 210 }],
          [3, { left: 100, right: 300, top: 240, bottom: 300 }],
        ]),
        400,
      ),
    ).toEqual([]);
    expect(surveyOtherwise(branches({}, 'platform == "aws"').rows, bounds, 400)).toEqual([
      {
        path: [
          { x: 300, y: 60 },
          { x: 388, y: 60 },
          { x: 388, y: 260 },
          { x: 300, y: 260 },
        ],
        arrow: { x: 308, y: 260 },
        label: { x: 344, y: 60 },
      },
    ]);
  });
});
