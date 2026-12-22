# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dynamic surveys.

A survey is pages of questions. Pages, questions and single choices can have a condition (`when`) on
earlier answers, in a small subset of Jinja's expression syntax that the browser evaluates the same way
(frontend/src/survey.ts; both are tested against tests/survey_cases.json):

    platform == "aws" and size in ["m", "l"]
    not backup or retention_days > 7
    region is defined

check() validates a definition (the JSON the template form makes from its YAML) and returns it in its
normalized form, or the problems with their paths ("pages[1].questions[0].when"). answer() checks a
launch's answers against it: it walks the pages in order, skips what's hidden, and returns the variables
of the visible questions, the secret ones apart.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from .schemas import RESERVED_VARS

TYPES = ("text", "textarea", "password", "integer", "float", "boolean", "choice", "multichoice")
MAX_PAGES, MAX_QUESTIONS, MAX_CHOICES, MAX_WHEN, MAX_TEXT = 50, 200, 500, 500, 10_000
VARIABLE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
PAGE_KEYS = {"title", "description", "when", "questions"}
QUESTION_KEYS = {"variable", "label", "help", "type", "required", "default", "min", "max", "pattern", "choices", "when"}
CHOICE_KEYS = {"value", "label", "when"}


class SurveyError(ValueError):
    """problems: [(path, message)]."""

    def __init__(self, problems: list[tuple[str, str]]):
        super().__init__("; ".join(f"{p}: {m}" if p else m for p, m in problems))
        self.problems = problems


# --- Conditions ---------------------------------------------------------------------------------------


class Undefined:
    """A variable of a hidden or unanswered question."""

    def __repr__(self) -> str:
        return "Undefined"


UNDEFINED = Undefined()
KEYWORDS = {"and", "or", "not", "in", "is", "defined", "true", "false", "True", "False", "none", "None"}
_TOKEN = re.compile(
    r"""
    \s*(?:
      (?P<str>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')
    | (?P<num>\d+(?:\.\d+)?)
    | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
    | (?P<op>==|!=|<=|>=|<|>|\(|\)|\[|\]|,|-)
    )""",
    re.VERBOSE,
)


class ConditionError(ValueError):
    pass


def _tokens(src: str) -> list[tuple[str, Any]]:
    out: list[tuple[str, Any]] = []
    pos, src = 0, src.rstrip()
    while pos < len(src):
        m = _TOKEN.match(src, pos)
        if not m or m.end() == pos:
            raise ConditionError(f"unexpected {src[pos:].strip()[:20]!r}")
        pos = m.end()
        if m["str"] is not None:
            out.append(("lit", re.sub(r"\\(.)", r"\1", m["str"][1:-1])))
        elif m["num"] is not None:
            out.append(("lit", float(m["num"]) if "." in m["num"] else int(m["num"])))
        elif m["name"] is not None:
            n = m["name"]
            if n in ("true", "True", "false", "False"):
                out.append(("lit", n.lower() == "true"))
            elif n in ("none", "None"):
                out.append(("lit", None))
            elif n in KEYWORDS:
                out.append(("kw", n))
            else:
                out.append(("name", n))
        else:
            out.append(("op", m["op"]))
    return out


class _Parser:
    def __init__(self, src: str):
        self.toks = _tokens(src)
        self.i = 0

    def peek(self, kind: str, value: Any = None) -> bool:
        if self.i >= len(self.toks):
            return False
        k, v = self.toks[self.i]
        return k == kind and (value is None or v == value)

    def take(self, kind: str, value: Any = None) -> Any:
        if not self.peek(kind, value):
            got = repr(self.toks[self.i][1]) if self.i < len(self.toks) else "the end"
            raise ConditionError(f"expected {value or kind}, got {got}")
        self.i += 1
        return self.toks[self.i - 1][1]

    def parse(self) -> tuple:
        node = self.or_()
        if self.i < len(self.toks):
            raise ConditionError(f"unexpected {self.toks[self.i][1]!r}")
        return node

    def or_(self) -> tuple:
        node = self.and_()
        while self.peek("kw", "or"):
            self.i += 1
            node = ("or", node, self.and_())
        return node

    def and_(self) -> tuple:
        node = self.not_()
        while self.peek("kw", "and"):
            self.i += 1
            node = ("and", node, self.not_())
        return node

    def not_(self) -> tuple:
        if self.peek("kw", "not"):
            self.i += 1
            return ("not", self.not_())
        return self.cmp()

    def cmp(self) -> tuple:
        left = self.operand()
        for op in ("==", "!=", "<=", ">=", "<", ">"):
            if self.peek("op", op):
                self.i += 1
                return ("cmp", op, left, self.operand())
        if self.peek("kw", "in"):
            self.i += 1
            return ("cmp", "in", left, self.operand())
        if self.peek("kw", "not") and self.i + 1 < len(self.toks) and self.toks[self.i + 1] == ("kw", "in"):
            self.i += 2
            return ("not", ("cmp", "in", left, self.operand()))
        if self.peek("kw", "is"):
            self.i += 1
            negate = self.peek("kw", "not")
            if negate:
                self.i += 1
            self.take("kw", "defined")
            if left[0] != "var":
                raise ConditionError("only a variable can be tested with 'is defined'")
            node = ("defined", left[1])
            return ("not", node) if negate else node
        return left

    def operand(self) -> tuple:
        if self.peek("op", "("):
            self.i += 1
            node = self.or_()
            self.take("op", ")")
            return node
        if self.peek("op", "["):
            self.i += 1
            items = []
            while not self.peek("op", "]"):
                items.append(self.operand())
                if not self.peek("op", "]"):
                    self.take("op", ",")
            self.i += 1
            return ("list", items)
        if self.peek("op", "-"):
            self.i += 1
            v = self.take("lit")
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConditionError("'-' only before a number")
            return ("lit", -v)
        if self.peek("lit"):
            return ("lit", self.take("lit"))
        if self.peek("name"):
            return ("var", self.take("name"))
        got = repr(self.toks[self.i][1]) if self.i < len(self.toks) else "the end"
        raise ConditionError(f"expected a value or variable, got {got}")


def parse_condition(src: str) -> tuple:
    if len(src) > MAX_WHEN:
        raise ConditionError(f"at most {MAX_WHEN} characters")
    if not src.strip():
        raise ConditionError("empty condition")
    return _Parser(src).parse()


def names(node: tuple) -> set[str]:
    kind = node[0]
    if kind == "var" or kind == "defined":
        return {node[1]}
    if kind == "lit":
        return set()
    if kind == "list":
        return set().union(*(names(n) for n in node[1])) if node[1] else set()
    if kind == "not":
        return names(node[1])
    if kind == "cmp":
        return names(node[2]) | names(node[3])
    return names(node[1]) | names(node[2])


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _eq(a: Any, b: Any) -> bool:
    if a is UNDEFINED or b is UNDEFINED:
        return False
    if _num(a) and _num(b):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_eq(x, y) for x, y in zip(a, b, strict=True))
    return type(a) is type(b) and a == b


def truthy(v: Any) -> bool:
    if v is UNDEFINED or v is None:
        return False
    return bool(v)


def evaluate(node: tuple, values: dict[str, Any]) -> Any:
    kind = node[0]
    if kind == "lit":
        return node[1]
    if kind == "var":
        return values.get(node[1], UNDEFINED)
    if kind == "list":
        return [evaluate(n, values) for n in node[1]]
    if kind == "defined":
        return node[1] in values
    if kind == "not":
        return not truthy(evaluate(node[1], values))
    if kind == "and":
        return truthy(evaluate(node[1], values)) and truthy(evaluate(node[2], values))
    if kind == "or":
        return truthy(evaluate(node[1], values)) or truthy(evaluate(node[2], values))
    op, a, b = node[1], evaluate(node[2], values), evaluate(node[3], values)
    if op == "==":
        return _eq(a, b)
    if op == "!=":
        return not _eq(a, b)
    if op == "in":
        if isinstance(b, list):
            return any(_eq(a, x) for x in b)
        return isinstance(a, str) and isinstance(b, str) and a in b
    if (_num(a) and _num(b)) or (isinstance(a, str) and isinstance(b, str)):
        return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
    return False


def holds(when: str | None, values: dict[str, Any]) -> bool:
    return when is None or truthy(evaluate(parse_condition(when), values))


# --- Definitions --------------------------------------------------------------------------------------


@dataclass
class _Check:
    problems: list[tuple[str, str]]

    def add(self, path: str, msg: str) -> None:
        self.problems.append((path, msg))


def _text(c: _Check, path: str, v: Any, required: bool = False, limit: int = 1000) -> str | None:
    if v is None:
        if required:
            c.add(path, "required")
        return None
    if not isinstance(v, str):
        c.add(path, "must be text")
        return None
    v = v.strip()
    if len(v) > limit:
        c.add(path, f"at most {limit} characters")
    if required and not v:
        c.add(path, "required")
    return v or None


def _when(c: _Check, path: str, v: Any, known: set[str]) -> str | None:
    if v is None:
        return None
    if isinstance(v, bool):
        c.add(path, 'a condition such as platform == "aws", not true or false')
        return None
    if not isinstance(v, str):
        c.add(path, 'must be a condition such as platform == "aws"')
        return None
    try:
        node = parse_condition(v)
    except ConditionError as e:
        c.add(path, f"invalid condition: {e}")
        return None
    unknown = sorted(names(node) - known)
    if unknown:
        c.add(
            path,
            f"unknown variable{'s' if len(unknown) > 1 else ''} {', '.join(unknown)}: "
            "conditions can only use the answers of earlier questions",
        )
    return v.strip()


def _scalar_value(v: Any) -> bool:
    return isinstance(v, str) or _num(v)


def _choices(c: _Check, path: str, raw: Any, known: set[str]) -> list[dict]:
    if not isinstance(raw, list) or not raw:
        c.add(path, "a list of choices")
        return []
    if len(raw) > MAX_CHOICES:
        c.add(path, f"at most {MAX_CHOICES} choices")
    out: list[dict] = []
    seen: list = []
    for i, ch in enumerate(raw):
        p = f"{path}[{i}]"
        if _scalar_value(ch):
            ch = {"value": ch}
        if not isinstance(ch, dict):
            c.add(p, "a value, or value with label and when")
            continue
        for k in sorted(set(ch) - CHOICE_KEYS):
            c.add(f"{p}.{k}", "unknown key")
        value = ch.get("value")
        if not _scalar_value(value) or (isinstance(value, float) and not math.isfinite(value)):
            c.add(f"{p}.value", "text or a number")
            continue
        if isinstance(value, str) and not value.strip():
            c.add(f"{p}.value", "must not be empty")
        label = _text(c, f"{p}.label", ch.get("label"), limit=200)
        when = _when(c, f"{p}.when", ch.get("when"), known)
        # The same value twice is fine if only one of them shows (dependent choices).
        if when is None and any(_eq(value, v) and w is None for v, w in seen):
            c.add(f"{p}.value", f"{value!r} twice")
        seen.append((value, when))
        out.append({"value": value, "label": label or str(value), "when": when})
    return out


def _bound(c: _Check, path: str, v: Any, integer: bool) -> int | float | None:
    if v is None:
        return None
    if not _num(v) or (integer and not float(v).is_integer()) or not math.isfinite(v):
        c.add(path, "a whole number" if integer else "a number")
        return None
    return int(v) if integer else v


def _question(c: _Check, path: str, raw: Any, known: set[str]) -> dict | None:
    if not isinstance(raw, dict):
        c.add(path, "a question with variable, label and type")
        return None
    for k in sorted(set(raw) - QUESTION_KEYS):
        c.add(f"{path}.{k}", "unknown key")
    variable = raw.get("variable")
    if not isinstance(variable, str) or not VARIABLE_RE.match(variable):
        c.add(f"{path}.variable", "a variable name: letters, digits and _, not starting with a digit")
        return None
    if variable in RESERVED_VARS or variable.startswith(("glodrik_", "ansible_")):
        c.add(f"{path}.variable", f"{variable} is managed by Ansible or Glodrik")
    qtype = raw.get("type", "text")
    if qtype not in TYPES:
        c.add(f"{path}.type", f"one of {', '.join(TYPES)}")
        return None
    required = raw.get("required", False)
    if not isinstance(required, bool):
        c.add(f"{path}.required", "true or false")
        required = False
    q: dict[str, Any] = {
        "variable": variable,
        "label": _text(c, f"{path}.label", raw.get("label"), limit=200) or variable,
        "help": _text(c, f"{path}.help", raw.get("help")),
        "type": qtype,
        "required": required and qtype != "boolean",
        "when": _when(c, f"{path}.when", raw.get("when"), known),
        "default": None,
        "min": None,
        "max": None,
        "pattern": None,
        "choices": None,
    }
    numeric = qtype in ("integer", "float")
    if qtype != "boolean":
        q["min"] = _bound(c, f"{path}.min", raw.get("min"), integer=not numeric or qtype == "integer")
        q["max"] = _bound(c, f"{path}.max", raw.get("max"), integer=not numeric or qtype == "integer")
        if not numeric and any(b is not None and b < 0 for b in (q["min"], q["max"])):
            c.add(f"{path}.min", "lengths and counts can't be negative")
        if q["min"] is not None and q["max"] is not None and q["min"] > q["max"]:
            c.add(f"{path}.max", "less than min")
    elif raw.get("min") is not None or raw.get("max") is not None:
        c.add(f"{path}.min", "not for a yes/no question")
    if raw.get("pattern") is not None:
        if qtype not in ("text", "textarea", "password"):
            c.add(f"{path}.pattern", "only for text")
        elif not isinstance(raw["pattern"], str):
            c.add(f"{path}.pattern", "a regular expression")
        else:
            try:
                re.compile(raw["pattern"])
                q["pattern"] = raw["pattern"]
            except re.error as e:
                c.add(f"{path}.pattern", f"invalid regular expression: {e}")
    if qtype in ("choice", "multichoice"):
        q["choices"] = _choices(c, f"{path}.choices", raw.get("choices"), known)
    elif raw.get("choices") is not None:
        c.add(f"{path}.choices", "only for choice and multichoice")
    if "default" in raw and raw["default"] is not None:
        if qtype == "password":
            c.add(f"{path}.default", "a password question's default is set apart, encrypted (password-defaults)")
        else:
            problem, value = _value(q, raw["default"], visible_choices=q["choices"])
            if problem:
                c.add(f"{path}.default", problem)
            else:
                q["default"] = value
    return q


def check(raw: Any) -> dict:
    """The normalized definition, or SurveyError. A map with pages (or questions, for one page)."""
    c = _Check([])
    if not isinstance(raw, dict):
        raise SurveyError([("", "a map with pages (or questions for a single page)")])
    if "questions" in raw and "pages" not in raw:
        for k in sorted(set(raw) - {"questions"}):
            c.add(k, "unknown key")
        raw_pages: Any = [{"questions": raw["questions"]}]
        prefix = ""
    else:
        for k in sorted(set(raw) - {"pages"}):
            c.add(k, "unknown key")
        raw_pages = raw.get("pages")
        prefix = "pages"
    if not isinstance(raw_pages, list) or not raw_pages:
        raise SurveyError([(prefix, "a list of pages")])
    if len(raw_pages) > MAX_PAGES:
        c.add("pages", f"at most {MAX_PAGES} pages")
    known: set[str] = set()
    pages, count = [], 0
    for pi, rp in enumerate(raw_pages):
        pp = f"pages[{pi}]" if prefix else ""
        if not isinstance(rp, dict):
            c.add(pp, "a page with questions")
            continue
        for k in sorted(set(rp) - PAGE_KEYS):
            c.add(f"{pp}.{k}" if pp else k, "unknown key")
        page: dict[str, Any] = {
            "title": _text(c, f"{pp}.title", rp.get("title"), limit=200) or f"Page {pi + 1}",
            "description": _text(c, f"{pp}.description", rp.get("description")),
            "when": _when(c, f"{pp}.when", rp.get("when"), known),
            "questions": [],
        }
        rq = rp.get("questions")
        qp = f"{pp}.questions" if pp else "questions"
        if not isinstance(rq, list) or not rq:
            c.add(qp, "a list of questions")
            continue
        for qi, raw_q in enumerate(rq):
            count += 1
            q = _question(c, f"{qp}[{qi}]", raw_q, known)
            if q:
                page["questions"].append(q)
                if q["type"] != "password":  # secret answers can't steer the survey
                    known.add(q["variable"])
        pages.append(page)
    if count > MAX_QUESTIONS:
        c.add("pages", f"at most {MAX_QUESTIONS} questions")
    if c.problems:
        raise SurveyError(c.problems)
    return {"pages": pages}


# --- Answers ------------------------------------------------------------------------------------------


def _value(q: dict, v: Any, visible_choices: list[dict] | None) -> tuple[str | None, Any]:
    """(problem, the value in its type). Empty answers are handled by the caller."""
    t = q["type"]
    lo, hi = q["min"], q["max"]
    if t in ("text", "textarea", "password"):
        if not isinstance(v, str):
            return "must be text", None
        if t != "textarea" and ("\n" in v or "\r" in v):
            return "a single line", None
        if len(v) > MAX_TEXT:
            return f"at most {MAX_TEXT} characters", None
        if lo is not None and len(v) < lo:
            return f"at least {lo} characters", None
        if hi is not None and len(v) > hi:
            return f"at most {hi} characters", None
        if q["pattern"] and not re.fullmatch(q["pattern"], v):
            return "doesn't match the expected format", None
        return None, v
    if t in ("integer", "float"):
        if isinstance(v, str):
            try:
                v = int(v) if t == "integer" else float(v)
            except ValueError:
                return "a whole number" if t == "integer" else "a number", None
        if not _num(v) or not math.isfinite(v) or (t == "integer" and not float(v).is_integer()):
            return "a whole number" if t == "integer" else "a number", None
        v = int(v) if t == "integer" else v
        if lo is not None and v < lo:
            return f"at least {lo}", None
        if hi is not None and v > hi:
            return f"at most {hi}", None
        return None, v
    if t == "boolean":
        if not isinstance(v, bool):
            return "true or false", None
        return None, v
    options = [ch["value"] for ch in visible_choices or []]
    if t == "choice":
        if not any(_eq(v, o) for o in options):
            return "not one of the choices", None
        return None, v
    if not isinstance(v, list):
        return "a list of choices", None
    if any(not any(_eq(x, o) for o in options) for x in v):
        return "not one of the choices", None
    if len({repr(x) for x in v}) != len(v):
        return "a choice twice", None
    if lo is not None and len(v) < lo:
        return f"at least {lo} choice{'s' if lo != 1 else ''}", None
    if hi is not None and len(v) > hi:
        return f"at most {hi} choice{'s' if hi != 1 else ''}", None
    return None, v


def _empty(v: Any) -> bool:
    return v is None or v == "" or v == []


def answer(
    spec: dict, answers: dict[str, Any], password_defaults: dict[str, str] | None = None
) -> tuple[dict[str, Any], dict[str, str]]:
    """The visible questions' values ({variable: value}) and the secret ones apart, or SurveyError with
    the problems by variable. A question left out gets its default; an empty answer leaves the variable
    unset, unless the question is required. A password question's default is in password_defaults, and an empty
    answer gets it too: the person launching doesn't know it. Answers to hidden questions are ignored."""
    password_defaults = password_defaults or {}
    values: dict[str, Any] = {}
    secrets: dict[str, str] = {}
    problems: list[tuple[str, str]] = []
    for page in spec["pages"]:
        if not holds(page["when"], values):
            continue
        for q in page["questions"]:
            if not holds(q["when"], values):
                continue
            var = q["variable"]
            if var in values or var in secrets:
                problems.append((var, "asked twice: two questions for it are shown"))
                continue
            choices = None
            if q["choices"] is not None:
                choices = [ch for ch in q["choices"] if holds(ch["when"], values)]
            v = answers[var] if var in answers else q["default"]
            if q["type"] == "password" and _empty(v) and var in password_defaults:
                v = password_defaults[var]
            if q["type"] == "boolean" and v is None:
                v = False
            if (
                q["type"] == "choice"
                and v is not None
                and q["default"] is not None
                and var not in answers
                and not any(_eq(v, ch["value"]) for ch in choices or [])
            ):
                v = None  # a default that isn't among the choices shown
            if _empty(v):
                if q["required"]:
                    problems.append((var, "required"))
                continue
            problem, value = _value(q, v, choices)
            if problem:
                problems.append((var, problem))
            elif q["type"] == "password":
                secrets[var] = value
            else:
                values[var] = value
    if problems:
        raise SurveyError(problems)
    return values, secrets


def variables(spec: dict) -> set[str]:
    return {q["variable"] for p in spec["pages"] for q in p["questions"]}


def password_questions(spec: dict | None) -> list[dict]:
    """The survey's password questions, in order."""
    return [q for p in (spec or {"pages": []})["pages"] for q in p["questions"] if q["type"] == "password"]


def check_password_default(q: dict, value: str) -> str | None:
    """What's wrong with a password question's default, if anything."""
    if _empty(value):
        return "empty: remove it instead"
    return _value(q, value, visible_choices=None)[0]
