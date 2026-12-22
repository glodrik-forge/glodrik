// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Dynamic surveys in the browser: the conditions and the checks of answers as the API
// has them (api/src/glodrik_api/survey.py), so the launch wizard shows and hides pages, questions and choices as
// they're answered, and finds the problems before the API does. Both are tested against api/tests/survey_cases.json.
// The definition itself is checked by the API (POST /surveys/check); parseSurveyYaml turns the form's YAML into
// what it checks and finds the line of each problem's path.
import { isMap, isSeq, LineCounter, parseDocument, type Node as YamlNode } from "yaml";

export type QuestionType =
  | "text"
  | "textarea"
  | "password"
  | "integer"
  | "float"
  | "boolean"
  | "choice"
  | "multichoice";
export type Scalar = string | number;
export interface SurveyChoice {
  value: Scalar;
  label: string;
  when: string | null;
}
export interface SurveyQuestion {
  variable: string;
  label: string;
  help: string | null;
  type: QuestionType;
  required: boolean;
  when: string | null;
  default: unknown;
  min: number | null;
  max: number | null;
  pattern: string | null;
  choices: SurveyChoice[] | null;
  /** A password question's default is set (in the browser only: launchSurvey); an empty answer gets it. */
  defaultSet?: boolean;
}
export interface SurveyPage {
  title: string;
  description: string | null;
  when: string | null;
  questions: SurveyQuestion[];
}
export interface Survey {
  pages: SurveyPage[];
}
export interface SurveyProblem {
  path: string;
  message: string;
}

// --- Conditions ----------------------------------------------------------------------------------------

const UNDEFINED = Symbol("undefined");
type Value = unknown;
export type ConditionNode = Node;
type Node =
  | ["lit", Value]
  | ["var", string]
  | ["list", Node[]]
  | ["defined", string]
  | ["not", Node]
  | ["and", Node, Node]
  | ["or", Node, Node]
  | ["cmp", string, Node, Node];
type Token = ["lit" | "kw" | "name" | "op", Value];

export class ConditionError extends Error {}

const KEYWORDS = new Set(["and", "or", "not", "in", "is", "defined"]);
const TOKEN =
  /\s*(?:("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|(\d+(?:\.\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|(==|!=|<=|>=|<|>|\(|\)|\[|\]|,|-))/y;
const MAX_WHEN = 500;

function tokens(src: string): Token[] {
  const out: Token[] = [];
  src = src.trimEnd();
  let pos = 0;
  while (pos < src.length) {
    TOKEN.lastIndex = pos;
    const m = TOKEN.exec(src);
    if (!m || TOKEN.lastIndex === pos)
      throw new ConditionError(`unexpected '${src.slice(pos).trim().slice(0, 20)}'`);
    pos = TOKEN.lastIndex;
    if (m[1] !== undefined) out.push(["lit", m[1].slice(1, -1).replace(/\\(.)/g, "$1")]);
    else if (m[2] !== undefined) out.push(["lit", Number(m[2])]);
    else if (m[3] !== undefined) {
      const n = m[3];
      if (n === "true" || n === "True") out.push(["lit", true]);
      else if (n === "false" || n === "False") out.push(["lit", false]);
      else if (n === "none" || n === "None") out.push(["lit", null]);
      else out.push([KEYWORDS.has(n) ? "kw" : "name", n]);
    } else out.push(["op", m[4]]);
  }
  return out;
}

class Parser {
  i = 0;
  constructor(private toks: Token[]) {}
  peek(kind: string, value?: Value) {
    const t = this.toks[this.i];
    return !!t && t[0] === kind && (value === undefined || t[1] === value);
  }
  got() {
    return this.i < this.toks.length ? `'${String(this.toks[this.i]![1])}'` : "the end";
  }
  take(kind: string, value?: Value): Value {
    if (!this.peek(kind, value))
      throw new ConditionError(`expected ${String(value ?? kind)}, got ${this.got()}`);
    return this.toks[this.i++]![1];
  }
  parse(): Node {
    const node = this.or();
    if (this.i < this.toks.length) throw new ConditionError(`unexpected ${this.got()}`);
    return node;
  }
  or(): Node {
    let node = this.and();
    while (this.peek("kw", "or")) {
      this.i++;
      node = ["or", node, this.and()];
    }
    return node;
  }
  and(): Node {
    let node = this.not();
    while (this.peek("kw", "and")) {
      this.i++;
      node = ["and", node, this.not()];
    }
    return node;
  }
  not(): Node {
    if (this.peek("kw", "not")) {
      this.i++;
      return ["not", this.not()];
    }
    return this.cmp();
  }
  cmp(): Node {
    const left = this.operand();
    for (const op of ["==", "!=", "<=", ">=", "<", ">"]) {
      if (this.peek("op", op)) {
        this.i++;
        return ["cmp", op, left, this.operand()];
      }
    }
    if (this.peek("kw", "in")) {
      this.i++;
      return ["cmp", "in", left, this.operand()];
    }
    const next = this.toks[this.i + 1];
    if (this.peek("kw", "not") && next && next[0] === "kw" && next[1] === "in") {
      this.i += 2;
      return ["not", ["cmp", "in", left, this.operand()]];
    }
    if (this.peek("kw", "is")) {
      this.i++;
      const negate = this.peek("kw", "not");
      if (negate) this.i++;
      this.take("kw", "defined");
      if (left[0] !== "var")
        throw new ConditionError("only a variable can be tested with 'is defined'");
      const node: Node = ["defined", left[1]];
      return negate ? ["not", node] : node;
    }
    return left;
  }
  operand(): Node {
    if (this.peek("op", "(")) {
      this.i++;
      const node = this.or();
      this.take("op", ")");
      return node;
    }
    if (this.peek("op", "[")) {
      this.i++;
      const items: Node[] = [];
      while (!this.peek("op", "]")) {
        items.push(this.operand());
        if (!this.peek("op", "]")) this.take("op", ",");
      }
      this.i++;
      return ["list", items];
    }
    if (this.peek("op", "-")) {
      this.i++;
      const v = this.take("lit");
      if (typeof v !== "number") throw new ConditionError("'-' only before a number");
      return ["lit", -v];
    }
    if (this.peek("lit")) return ["lit", this.take("lit")];
    if (this.peek("name")) return ["var", this.take("name") as string];
    throw new ConditionError(`expected a value or variable, got ${this.got()}`);
  }
}

const parsed = new Map<string, Node>();

export function parseCondition(src: string): Node {
  const hit = parsed.get(src);
  if (hit) return hit;
  if (src.length > MAX_WHEN) throw new ConditionError(`at most ${MAX_WHEN} characters`);
  if (!src.trim()) throw new ConditionError("empty condition");
  const node = new Parser(tokens(src)).parse();
  parsed.set(src, node);
  return node;
}

const isNum = (v: Value): v is number => typeof v === "number";

function eq(a: Value, b: Value): boolean {
  if (a === UNDEFINED || b === UNDEFINED) return false;
  if (Array.isArray(a) && Array.isArray(b))
    return a.length === b.length && a.every((x, i) => eq(x, b[i]));
  return typeof a === typeof b && a === b;
}

export function truthy(v: Value): boolean {
  if (v === UNDEFINED || v === null || v === undefined) return false;
  if (Array.isArray(v)) return v.length > 0;
  return Boolean(v);
}

export function evaluate(node: Node, values: Record<string, Value>): Value {
  switch (node[0]) {
    case "lit":
      return node[1];
    case "var":
      return Object.hasOwn(values, node[1]) ? values[node[1]] : UNDEFINED;
    case "list":
      return node[1].map((n) => evaluate(n, values));
    case "defined":
      return Object.hasOwn(values, node[1]);
    case "not":
      return !truthy(evaluate(node[1], values));
    case "and":
      return truthy(evaluate(node[1], values)) && truthy(evaluate(node[2], values));
    case "or":
      return truthy(evaluate(node[1], values)) || truthy(evaluate(node[2], values));
    case "cmp": {
      const [, op, an, bn] = node;
      const a = evaluate(an, values),
        b = evaluate(bn, values);
      if (op === "==") return eq(a, b);
      if (op === "!=") return !eq(a, b);
      if (op === "in") {
        if (Array.isArray(b)) return b.some((x) => eq(a, x));
        return typeof a === "string" && typeof b === "string" && b.includes(a);
      }
      if ((isNum(a) && isNum(b)) || (typeof a === "string" && typeof b === "string")) {
        return op === "<" ? a < b : op === "<=" ? a <= b : op === ">" ? a > b : a >= b;
      }
      return false;
    }
  }
}

export const holds = (when: string | null, values: Record<string, Value>) =>
  when === null || truthy(evaluate(parseCondition(when), values));

/** Variables read by a visibility condition, in expression order. */
export function conditionVariables(when: string): string[] {
  function names(node: Node): string[] {
    switch (node[0]) {
      case "lit":
        return [];
      case "var":
      case "defined":
        return [node[1]];
      case "list":
        return node[1].flatMap(names);
      case "not":
        return names(node[1]);
      case "and":
      case "or":
        return [...names(node[1]), ...names(node[2])];
      case "cmp":
        return [...names(node[2]), ...names(node[3])];
    }
  }
  return [...new Set(names(parseCondition(when)))];
}

// --- Answers -------------------------------------------------------------------------------------------

const MAX_TEXT = 10_000;
const length = (s: string) => [...s].length;
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** [problem, value]: the value in its type, or what's wrong with it. Empty answers are the caller's. */
export function checkValue(
  q: SurveyQuestion,
  v: Value,
  choices: SurveyChoice[] | null,
): [string | null, Value] {
  const { type: t, min: lo, max: hi } = q;
  if (t === "text" || t === "textarea" || t === "password") {
    if (typeof v !== "string") return ["must be text", null];
    if (t !== "textarea" && /[\n\r]/.test(v)) return ["a single line", null];
    if (length(v) > MAX_TEXT) return [`at most ${MAX_TEXT} characters`, null];
    if (lo !== null && length(v) < lo) return [`at least ${lo} characters`, null];
    if (hi !== null && length(v) > hi) return [`at most ${hi} characters`, null];
    if (q.pattern !== null) {
      let ok = true;
      try {
        ok = new RegExp(`^(?:${q.pattern})$`).test(v);
      } catch {
        /* the API checked it; Python's syntax */
      }
      if (!ok) return ["doesn't match the expected format", null];
    }
    return [null, v];
  }
  if (t === "integer" || t === "float") {
    const what = t === "integer" ? "a whole number" : "a number";
    let n = v;
    if (typeof n === "string") {
      const s = n.trim();
      n = (t === "integer" ? /^[+-]?\d+$/ : /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/).test(s)
        ? Number(s)
        : NaN;
    }
    if (typeof n !== "number" || !Number.isFinite(n) || (t === "integer" && !Number.isInteger(n)))
      return [what, null];
    if (lo !== null && n < lo) return [`at least ${lo}`, null];
    if (hi !== null && n > hi) return [`at most ${hi}`, null];
    return [null, n];
  }
  if (t === "boolean") return typeof v === "boolean" ? [null, v] : ["true or false", null];
  const options = (choices ?? []).map((c) => c.value);
  if (t === "choice")
    return options.some((o) => eq(v, o)) ? [null, v] : ["not one of the choices", null];
  if (!Array.isArray(v)) return ["a list of choices", null];
  if (v.some((x) => !options.some((o) => eq(x, o)))) return ["not one of the choices", null];
  if (new Set(v.map((x) => JSON.stringify(x))).size !== v.length) return ["a choice twice", null];
  if (lo !== null && v.length < lo) return [`at least ${plural(lo, "choice")}`, null];
  if (hi !== null && v.length > hi) return [`at most ${plural(hi, "choice")}`, null];
  return [null, v];
}

const empty = (v: Value) =>
  v === null || v === undefined || v === "" || (Array.isArray(v) && v.length === 0);

export interface ShownQuestion {
  question: SurveyQuestion;
  index: number;
  /** The choices shown (their conditions hold), for choice and multichoice. */
  choices: SurveyChoice[] | null;
  /** What it's answered with, or the default: as the field shows it. */
  value: Value;
  problem: string | null;
}
export interface ShownPage {
  page: SurveyPage;
  index: number;
  questions: ShownQuestion[];
}
export interface Walk {
  pages: ShownPage[];
  values: Record<string, Value>;
  secrets: Record<string, string>;
  /** [variable, problem] in order, as the API reports them. */
  problems: [string, string][];
}

/** Walks the survey as the API does (survey.answer): pages in order, skipping what's hidden. answer(question,
 * page index, question index) gives a question's answer or undefined for none (then its default applies). With
 * forgiving, an answer that's no longer one of the choices shown counts as none, as in the wizard when an earlier
 * answer changes. */
export function walk(
  survey: Survey,
  answer: (q: SurveyQuestion, page: number, index: number) => Value,
  forgiving = false,
): Walk {
  const values: Record<string, Value> = {};
  const secrets: Record<string, string> = {};
  const problems: [string, string][] = [];
  const pages: ShownPage[] = [];
  survey.pages.forEach((page, pi) => {
    if (!holds(page.when, values)) return;
    const shown: ShownPage = { page, index: pi, questions: [] };
    pages.push(shown);
    page.questions.forEach((q, qi) => {
      if (!holds(q.when, values)) return;
      const choices = q.choices ? q.choices.filter((c) => holds(c.when, values)) : null;
      let given = answer(q, pi, qi);
      if (forgiving && given !== undefined && choices && !empty(given)) {
        const ok = (x: Value) => choices.some((c) => eq(x, c.value));
        if (q.type === "choice" ? !ok(given) : Array.isArray(given) && !given.every(ok))
          given = undefined;
      }
      let v = given !== undefined ? given : q.default;
      if (q.type === "boolean" && (v === null || v === undefined)) v = false;
      if (
        q.type === "choice" &&
        given === undefined &&
        v !== null &&
        q.default !== null &&
        !(choices ?? []).some((c) => eq(v, c.value))
      )
        v = null;
      const item: ShownQuestion = { question: q, index: qi, choices, value: v, problem: null };
      shown.questions.push(item);
      if (Object.hasOwn(values, q.variable) || Object.hasOwn(secrets, q.variable)) {
        item.problem = "asked twice: two questions for it are shown";
      } else if (empty(v)) {
        if (q.required) item.problem = "required";
      } else {
        const [problem, value] = checkValue(q, v, choices);
        if (problem) item.problem = problem;
        else if (q.type === "password") secrets[q.variable] = value as string;
        else values[q.variable] = value;
      }
      if (item.problem) problems.push([q.variable, item.problem]);
    });
  });
  return { pages, values, secrets, problems };
}

/** A problem as a field's message: its first letter capital. */
export const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** The survey a launch asks: none while it's off. A password question with a default isn't required there, as
 * the API gives an empty answer the default. */
export function launchSurvey(t: {
  survey: Survey | null;
  survey_enabled: boolean;
  survey_password_defaults: string[];
}): Survey | null {
  if (!t.survey || !t.survey_enabled) return null;
  const set = new Set(t.survey_password_defaults);
  if (!set.size) return t.survey;
  return {
    pages: t.survey.pages.map((page) => ({
      ...page,
      questions: page.questions.map((q) =>
        q.type === "password" && set.has(q.variable)
          ? { ...q, required: false, defaultSet: true }
          : q,
      ),
    })),
  };
}

/** The API's answer(): by variable, as a launch sends them. */
export const answerByVariable = (survey: Survey, answers: Record<string, Value>) =>
  walk(survey, (q) => (Object.hasOwn(answers, q.variable) ? answers[q.variable] : undefined));

// --- The form's YAML -----------------------------------------------------------------------------------

export interface SurveyYaml {
  /** The definition as JSON for the API, or null with a syntax error. */
  data: unknown;
  error: { line: number; message: string } | null;
  /** The line of a problem's path (pages[1].questions[0].when), or of the nearest part of it that exists. */
  lineOf: (path: string) => number;
}

export function parseSurveyYaml(text: string): SurveyYaml {
  const counter = new LineCounter();
  const doc = parseDocument(text, { uniqueKeys: true, lineCounter: counter });
  const err = doc.errors[0];
  if (err) {
    const line = err.linePos?.[0]?.line ?? 1;
    return {
      data: null,
      error: {
        line,
        message: err.message.split("\n")[0]!.replace(/ at line \d+, column \d+:?$/, ""),
      },
      lineOf: () => line,
    };
  }
  const lineOf = (path: string) => {
    let node: unknown = doc.contents;
    let line = 1;
    const at = (n: unknown) => {
      const start = (n as YamlNode | null)?.range?.[0];
      if (start !== undefined) line = counter.linePos(start).line;
    };
    at(node);
    for (const part of path.match(/[^.[\]]+/g) ?? []) {
      if (isMap(node)) {
        const pair = node.items.find(
          (p) => String((p.key as { value?: unknown } | null)?.value) === part,
        );
        if (!pair) break;
        at(pair.key);
        node = pair.value;
        if (pair.value) at(pair.value);
      } else if (isSeq(node) && /^\d+$/.test(part)) {
        node = node.items[Number(part)];
        if (!node) break;
        at(node);
      } else break;
    }
    return line;
  };
  try {
    return { data: doc.toJS() ?? null, error: null, lineOf };
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    return { data: null, error: { line: 1, message }, lineOf };
  }
}

/** How a secret answer shows wherever variables are shown. */
export const SECRET = "••••••";

/** The extra variables a launch with these answers sets, for the review step and the preview. */
export const summary = (w: Walk) => ({
  ...w.values,
  ...Object.fromEntries(Object.keys(w.secrets).map((k) => [k, SECRET])),
});
