// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import {
  ConditionError,
  type ConditionNode,
  conditionVariables,
  parseCondition,
  type QuestionType,
  SECRET,
  type Survey,
  type SurveyPage,
  type SurveyQuestion,
} from "./survey";

export const QUESTION_TYPES: Record<QuestionType, string> = {
  text: "Text",
  textarea: "Multiline text",
  password: "Password",
  integer: "Integer",
  float: "Number",
  boolean: "Boolean",
  choice: "Choice",
  multichoice: "Multiple choice",
};

export interface SurveyRule {
  kind: "section" | "question" | "choice";
  condition: string;
  label: string;
  target: string | undefined;
  sources: QuestionEntry[];
  /** For `variable == value` and `variable in [values]`: the values it allows. */
  branch?: Branch;
}

type Branch = { variable: string; values: unknown[] };

function branchOf(condition: string): Branch | undefined {
  let node: ConditionNode;
  try {
    node = parseCondition(condition);
  } catch {
    return undefined;
  }
  if (node[0] !== "cmp" || node[2][0] !== "var") return undefined;
  const [, op, [, variable], right] = node;
  if (op === "==" && right[0] === "lit") return { variable, values: [right[1]] };
  if (op === "in" && right[0] === "list" && right[1].every((item) => item[0] === "lit")) {
    return { variable, values: right[1].map((item) => item[1]) };
  }
  return undefined;
}

const sameSources = (a: SurveyRule, b: SurveyRule) =>
  a.sources.length === b.sources.length &&
  a.sources.every(({ id }, index) => id === b.sources[index]?.id);

/** Whether a section joins the row before it: side by side only when no two of them can be shown together, that
 * is, each allows other values of the same answer. */
function exclusive(row: SectionEntry[] | undefined, rule: SurveyRule | undefined) {
  const branch = rule?.branch;
  return (
    !!branch &&
    !!row &&
    row.every(
      ({ rule: other }) =>
        other?.branch?.variable === branch.variable &&
        sameSources(other, rule) &&
        other.branch.values.every((value) => !branch.values.includes(value)),
    )
  );
}

/** Whether a row of branches always shows one of them: they read one always-shown required choice without
 * conditional choices, and together allow each of its values. Anything else may show none. */
export function surveyExhaustive(row: SectionEntry[]) {
  const source = row[0]?.rule?.sources;
  if (!row.every(({ rule }) => rule?.branch) || source?.length !== 1) return false;
  const { question, visibility } = source[0]!;
  if (
    question.type !== "choice" ||
    !question.required ||
    visibility.length ||
    !question.choices?.length ||
    question.choices.some(({ when }) => when)
  )
    return false;
  const allowed = new Set(row.flatMap(({ rule }) => rule!.branch!.values));
  return question.choices.every(({ value }) => allowed.has(value));
}

export interface QuestionEntry {
  id: string;
  sectionIndex: number;
  question: SurveyQuestion;
  title: string;
  visibility: SurveyRule[];
}

export interface SectionEntry {
  index: number;
  title: string;
  page: SurveyPage;
  questions: QuestionEntry[];
  rule?: SurveyRule;
}

/** Model a saved definition in wizard order. Alternative questions may set the same variable, so keep every
 * earlier non-secret source, and give questions IDs based on position instead of variable name. */
export function surveyOverview(survey: Survey) {
  const known = new Map<string, QuestionEntry[]>();
  const controls = new Map<string, SurveyRule[]>();
  const sections: SectionEntry[] = [];
  const rows: SectionEntry[][] = [];

  function rule(
    kind: SurveyRule["kind"],
    condition: string,
    label: string,
    target: string | undefined,
  ): SurveyRule {
    let sources: QuestionEntry[] = [];
    try {
      sources = conditionVariables(condition).flatMap((variable) => known.get(variable) ?? []);
    } catch (error) {
      // Keep the stored expression visible even if it came from an older server with different syntax.
      if (!(error instanceof ConditionError)) throw error;
    }
    const result: SurveyRule = {
      kind,
      condition,
      label,
      target,
      sources,
      branch: branchOf(condition),
    };
    for (const source of sources) {
      const previous = controls.get(source.id) ?? [];
      previous.push(result);
      controls.set(source.id, previous);
    }
    return result;
  }

  for (const [sectionIndex, page] of survey.pages.entries()) {
    const title = page.title || `Page ${sectionIndex + 1}`;
    const sectionRule = page.when
      ? rule("section", page.when, title, page.questions.length ? `${sectionIndex}.0` : undefined)
      : undefined;
    const section: SectionEntry = {
      index: sectionIndex,
      title,
      page,
      questions: [],
      rule: sectionRule,
    };
    if (exclusive(rows.at(-1), sectionRule)) rows.at(-1)!.push(section);
    else rows.push([section]);
    sections.push(section);

    for (const [index, question] of page.questions.entries()) {
      const id = `${sectionIndex}.${index}`;
      const visibility = sectionRule ? [sectionRule] : [];
      if (question.when) visibility.push(rule("question", question.when, question.label, id));
      for (const choice of question.choices ?? []) {
        if (choice.when) rule("choice", choice.when, `${question.label} · ${choice.label}`, id);
      }
      const entry = { id, sectionIndex, question, title, visibility };
      section.questions.push(entry);
      if (question.type !== "password") {
        const previous = known.get(question.variable) ?? [];
        previous.push(entry);
        known.set(question.variable, previous);
      }
    }
  }

  return { sections, rows, controls, questions: sections.flatMap((section) => section.questions) };
}

/** Share an inset only when consecutive questions read the same earlier answers in the same condition. */
export function surveyQuestionGroups(questions: QuestionEntry[]) {
  const groups: { questions: QuestionEntry[]; rule?: SurveyRule }[] = [];
  for (const entry of questions) {
    const rule = entry.visibility.find(({ kind }) => kind === "question");
    const previous = groups.at(-1);
    if (rule && previous?.rule?.condition === rule.condition && sameSources(previous.rule, rule)) {
      previous.questions.push(entry);
    } else {
      groups.push({ questions: [entry], rule });
    }
  }
  return groups;
}

export function surveyDefault(question: SurveyQuestion): string | null {
  const value = question.default;
  if (value == null || value === "" || (Array.isArray(value) && !value.length)) return null;
  if (question.type === "password") return SECRET;
  return Array.isArray(value) ? value.join(", ") : String(value);
}

type NodeBounds = Pick<DOMRect, "left" | "right" | "top" | "bottom">;
type Point = { x: number; y: number };
type Continuation = { paths: Point[][]; arrow: Point };
const center = (node: NodeBounds) => (node.left + node.right) / 2;

function orthogonal(from: Point, to: Point): Point[] {
  if (from.x === to.x) return [from, to];
  const rail = Math.round((from.y + to.y) / 2);
  return [from, { x: from.x, y: rail }, { x: to.x, y: rail }, to];
}

/** Orthogonal connectors in map-local coordinates. Use a side lane when a direct fork would cross another card. */
export function surveyConnections(
  sections: SectionEntry[],
  bounds: Map<number, NodeBounds>,
): Point[][] {
  return sections.flatMap((section) => {
    const target = bounds.get(section.index);
    if (!target) return [];
    const to = { x: center(target), y: target.top - 8 };
    const sources = new Set(section.rule?.sources.map(({ sectionIndex }) => sectionIndex));
    return [...sources].flatMap((index) => {
      const source = bounds.get(index);
      if (!source || source.bottom >= to.y) return [];
      const from = { x: center(source), y: source.bottom };
      const obstructed = [...bounds].some(
        ([id, node]) =>
          id !== index && id !== section.index && node.bottom > from.y + 1 && node.top < to.y,
      );
      if (!obstructed) return [orthogonal(from, to)];
      const lane = 7 + (index % 4) * 4;
      return [
        [
          from,
          { x: from.x, y: from.y + 6 },
          { x: lane, y: from.y + 6 },
          { x: lane, y: to.y - 6 },
          { x: to.x, y: to.y - 6 },
          to,
        ],
      ];
    });
  });
}

/** Show the flow into the next always-visible section, including where branches rejoin. */
export function surveyContinuations(
  rows: SectionEntry[][],
  bounds: Map<number, NodeBounds>,
): Continuation[] {
  return rows.flatMap((row, index) => {
    const next = rows[index + 1];
    if (next?.length !== 1 || next[0]!.rule) return [];
    const target = bounds.get(next[0]!.index);
    if (!target) return [];
    const sources = row
      .map((section) => bounds.get(section.index))
      .filter((source) => source !== undefined);
    const bottom = sources[0]?.bottom;
    const arrow = { x: center(target), y: target.top - 8 };
    if (
      sources.length !== row.length ||
      bottom === undefined ||
      bottom >= arrow.y ||
      sources.some((source) => Math.abs(source.bottom - bottom) > 1)
    )
      return [];
    if (sources.length === 1) {
      return [{ paths: [orthogonal({ x: center(sources[0]!), y: bottom }, arrow)], arrow }];
    }
    const rail = (Math.max(...sources.map((source) => source.bottom)) + arrow.y) / 2;
    const centers = [arrow.x, ...sources.map(center)];
    const paths = sources.map((source) => {
      const x = center(source);
      return [
        { x, y: source.bottom },
        { x, y: rail },
      ];
    });
    paths.push(
      [
        { x: Math.min(...centers), y: rail },
        { x: Math.max(...centers), y: rail },
      ],
      [{ x: arrow.x, y: rail }, arrow],
    );
    return [{ paths, arrow }];
  });
}

export type Otherwise = { path: Point[]; arrow: Point; label: Point };

/** The way past a row of conditional sections that may all stay hidden: from the section before them, along the
 * map's right edge, into the next always-visible section's side. */
export function surveyOtherwise(
  rows: SectionEntry[][],
  bounds: Map<number, NodeBounds>,
  width: number,
): Otherwise[] {
  return rows.flatMap((row, index) => {
    const before = rows[index - 1];
    const after = rows[index + 1];
    if (
      !row[0]?.rule ||
      surveyExhaustive(row) ||
      before?.length !== 1 ||
      after?.length !== 1 ||
      after[0]!.rule
    )
      return [];
    const from = bounds.get(before[0]!.index);
    const to = bounds.get(after[0]!.index);
    if (!from || !to || to.top <= from.bottom) return [];
    const lane = width - 12;
    const start = { x: from.right, y: from.bottom - 20 };
    const end = { x: to.right + 8, y: to.top + 20 };
    return [
      {
        path: [start, { x: lane, y: start.y }, { x: lane, y: end.y }, { x: to.right, y: end.y }],
        arrow: end,
        label: { x: (from.right + lane) / 2, y: start.y },
      },
    ];
  });
}
