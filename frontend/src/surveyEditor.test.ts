// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import {
  editSurvey,
  newSurveyQuestion,
  readSurveyEditor,
  surveyNumber,
  type SurveyEdit,
} from "./surveyEditor";
import { parseSurveyYaml } from "./survey";

const edit = (source: string, action: SurveyEdit) => editSurvey(readSurveyEditor(source)!, action);
const data = (source: string) => parseSurveyYaml(source).data;

describe("editing a survey as YAML nodes", () => {
  it("starts an empty survey and can remove its last section", () => {
    const section = edit("", {
      kind: "add",
      path: ["pages"],
      value: { title: "Deployment", questions: [] },
    });
    const question = newSurveyQuestion(readSurveyEditor(section)!.pages);
    const source = edit(section, { kind: "add", path: ["pages", 0, "questions"], value: question });
    expect(data(source)).toEqual({
      pages: [{ title: "Deployment", questions: [{ variable: "question_1", type: "text" }] }],
    });
    expect(edit(source, { kind: "remove", path: ["pages", 0] })).toBe("");
  });

  it("preserves the shorthand, scalar types, and comments outside and inside edited nodes", () => {
    const source =
      "# Job answers\nquestions: # One page\n  - variable: size\n    type: choice\n    choices:\n      - 2 # Medium\n      - '4'\n";
    const result = edit(source, {
      kind: "fields",
      path: ["pages", 0, "questions", 0, "choices", 0],
      fields: { label: "Two cores" },
    });
    expect(result).toContain("# Job answers");
    expect(result).toContain("# One page");
    expect(result).toContain("# Medium");
    expect(data(result)).toEqual({
      questions: [
        { variable: "size", type: "choice", choices: [{ value: 2, label: "Two cores" }, "4"] },
      ],
    });
    const promoted = edit(result, {
      kind: "fields",
      path: ["pages", 0],
      fields: { title: "Compute" },
    });
    expect(promoted).toContain("# One page");
    expect(data(promoted)).toEqual({ pages: [{ title: "Compute", ...(data(result) as object) }] });
  });

  it("moves choices, questions and sections with their nodes", () => {
    const source =
      "pages:\n  - title: One\n    questions:\n      - variable: country\n      - variable: region\n        when: country is defined\n  - title: Two\n    questions: []\n";
    const question = edit(source, { kind: "move", path: ["pages", 0, "questions", 1], offset: -1 });
    const pages = edit(question, { kind: "move", path: ["pages", 0], offset: 1 });
    expect(
      readSurveyEditor(pages)?.pages.map(({ title, questions }) => [
        title,
        questions.map(({ variable, when }) => [variable, when]),
      ]),
    ).toEqual([
      ["Two", []],
      [
        "One",
        [
          ["region", "country is defined"],
          ["country", undefined],
        ],
      ],
    ]);
  });

  it("removes emptied fields instead of writing null or empty strings, but keeps required keys", () => {
    const source = "questions:\n  - variable: x\n    help: hi\n    when: y is defined\n";
    const result = edit(source, {
      kind: "fields",
      path: ["pages", 0, "questions", 0],
      fields: { help: "", when: null, label: "" },
    });
    expect(result).toBe("questions:\n  - variable: x\n");
    expect(
      edit(source, {
        kind: "fields",
        path: ["pages", 0, "questions", 0],
        fields: { variable: "" },
      }),
    ).toContain('variable: ""');
  });

  it("leaves malformed YAML and aliases for the YAML editor", () => {
    expect(readSurveyEditor("pages: [")).toBeNull();
    expect(readSurveyEditor("questions: [*missing]")).toBeNull();
    expect(parseSurveyYaml("questions: [*missing]").error?.message).toContain("Unresolved alias");
  });

  it("keeps incomplete numbers visible for validation", () => {
    expect(["", "1.", "-2.5", "42"].map(surveyNumber)).toEqual([null, "1.", -2.5, 42]);
  });
});
