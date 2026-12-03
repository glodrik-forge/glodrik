// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { isMap, isScalar, isSeq, parseDocument, visit } from "yaml";

type Fields = Record<string, unknown>;
export type EditorChoice = Fields | string | number;
export type EditorQuestion = Fields & { choices?: EditorChoice[] | null };
export type EditorPage = Fields & { questions: EditorQuestion[] };
export type SurveyPath = (string | number)[];

export type SurveyEdit =
  | { kind: "fields"; path: SurveyPath; fields: Fields }
  | { kind: "add"; path: SurveyPath; value: Fields }
  | { kind: "remove"; path: SurveyPath }
  | { kind: "move"; path: SurveyPath; offset: -1 | 1 };

const REQUIRED_FIELDS = new Set(["variable", "value"]);
const isRecord = (value: unknown): value is Fields =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const isChoice = (value: unknown): value is EditorChoice =>
  isRecord(value) || typeof value === "string" || typeof value === "number";
const isQuestion = (value: unknown): value is EditorQuestion =>
  isRecord(value) &&
  (value.choices == null || (Array.isArray(value.choices) && value.choices.every(isChoice)));
const isPage = (value: unknown): value is EditorPage =>
  isRecord(value) && Array.isArray(value.questions) && value.questions.every(isQuestion);

export function readSurveyEditor(source: string) {
  const document = parseDocument(source);
  if (document.errors.length || document.warnings.length) return null;
  // Reordering aliased nodes can move a reference ahead of its anchor.
  let hasAliases = false;
  visit(document, {
    // biome-ignore lint/correctness/noComponentHookFactories: a YAML visitor, not a component
    Alias: () => {
      hasAliases = true;
      return visit.BREAK;
    },
  });
  if (hasAliases) return null;

  const raw: unknown = document.toJS();
  if (!source.trim()) return { document, pages: [] as EditorPage[], shorthand: false };
  if (!isRecord(raw)) return null;
  if (Array.isArray(raw.pages) && raw.pages.every(isPage))
    return { document, pages: raw.pages, shorthand: false };
  if (!Object.hasOwn(raw, "pages") && isPage(raw))
    return { document, pages: [{ questions: raw.questions }], shorthand: true };
  return null;
}

type EditableSurvey = NonNullable<ReturnType<typeof readSurveyEditor>>;

export const surveyChoiceFields = (choice: EditorChoice): Fields =>
  isRecord(choice) ? choice : { value: choice };

export function editSurvey(model: EditableSurvey, edit: SurveyEdit): string {
  const document = model.document.clone();
  let path = edit.path;
  if (model.shorthand) {
    if (path[2] === "questions") {
      path = path.slice(2);
    } else {
      // Keep the questions node and its comments when promoting the shorthand to an explicit section.
      const root = document.contents;
      const pair = isMap(root)
        ? root.items.find(({ key }) => String(key) === "questions")
        : undefined;
      document.delete("questions");
      document.set("pages", document.createNode([{ questions: [] }]));
      const section = document.getIn(["pages", 0], true);
      if (pair && isMap(section)) section.items[0] = pair;
    }
  }

  if (edit.kind === "fields") {
    const current = document.getIn(path);
    if (typeof current === "string" || typeof current === "number") {
      const previous = document.getIn(path, true);
      const replacement = document.createNode({ value: current });
      if (isScalar(previous)) {
        replacement.comment = previous.comment;
        replacement.commentBefore = previous.commentBefore;
      }
      document.setIn(path, replacement);
    }
    for (const [field, value] of Object.entries(edit.fields)) {
      // An emptied field leaves the YAML; the keys a question or choice needs stay for validation to report.
      if ((value == null || value === "") && !REQUIRED_FIELDS.has(field))
        document.deleteIn([...path, field]);
      else
        document.setIn([...path, field], Array.isArray(value) ? document.createNode(value) : value);
    }
  } else if (edit.kind === "add") {
    const list = document.getIn(path, true);
    if (isSeq(list)) list.add(document.createNode(edit.value));
    else document.setIn(path, document.createNode([edit.value]));
  } else if (edit.kind === "move") {
    const list = document.getIn(path.slice(0, -1), true);
    const from = Number(path.at(-1));
    const to = from + edit.offset;
    if (isSeq(list) && from >= 0 && from < list.items.length && to >= 0 && to < list.items.length) {
      const [item] = list.items.splice(from, 1);
      list.items.splice(to, 0, item);
    }
  } else {
    document.deleteIn(path);
    if (path.length === 2 && path[0] === "pages" && model.pages.length === 1) return "";
  }

  return document.toString();
}

export function newSurveyQuestion(pages: EditorPage[]): EditorQuestion {
  const names = new Set(
    pages.flatMap(({ questions }) => questions.map(({ variable }) => variable)),
  );
  let index = 1;
  while (names.has(`question_${index}`)) index += 1;
  return { variable: `question_${index}`, type: "text" };
}

/** Partial numeric input remains text so validation can report it and the user can finish typing. */
export function surveyNumber(value: string): number | string | null {
  if (!value.trim()) return null;
  return /^[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?$/i.test(value) &&
    Number.isFinite(Number(value))
    ? Number(value)
    : value;
}
