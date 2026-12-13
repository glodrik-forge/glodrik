// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Variables in forms and on pages (templates' extra variables, hosts, groups, an inventory's own) as YAML, the way
 * Ansible writes them. One editor and one view for all of them. The API stores and sends JSON; YAML 1.2's core
 * schema maps onto it (no dates, no custom tags but Ansible's !vault), so what's typed is what's stored. An encrypted
 * value is JSON's {"__ansible_vault": "$ANSIBLE_VAULT;…"} (as ansible-inventory writes it) and YAML's `!vault |`.
 *
 * The field checks as it's typed, for people new to YAML: where it's wrong in plain words, values that don't mean
 * what Ansible's YAML 1.1 would make of them (yes, 1.10, 0755), and variables Glodrik sets itself. */

import {
  CodeBlock,
  CodeBlockCode,
  FormHelperText,
  HelperText,
  HelperTextItem,
  TextArea,
} from "@patternfly/react-core";
import { useEffect, useState } from "react";
import { isMap, isScalar, LineCounter, parseDocument, Scalar, stringify, visit } from "yaml";
import { api } from "../api";

export interface VarsProblem {
  line: number;
  col?: number;
  message: string;
  text?: string;
}
export interface VarsCheck {
  /** The mapping, or null when it can't be saved (a syntax error, not a mapping, a reserved variable). */
  vars: Record<string, unknown> | null;
  error: VarsProblem | null;
  warnings: VarsProblem[];
}

/** Plain words for the parser's errors beginners meet most. */
const HINTS: Record<string, string> = {
  TAB_AS_INDENT: "Indent with spaces, not tabs.",
  MULTILINE_IMPLICIT_KEY: "Put a space after the colon: name: value.",
  BAD_INDENT: 'Keys at the same level start in the same column; list items start with "- ".',
  DUPLICATE_KEY: "This name is set above already: set each variable once.",
  MISSING_CHAR: "A quote or bracket isn't closed.",
  BLOCK_AS_IMPLICIT_KEY: 'A value with ": " in it needs quotes, e.g. url: "http://host:80/x".',
};

/** The variables Glodrik sets itself, and the values some may still have (ansible_connection: local). */
export interface Reserved {
  names: Set<string>;
  allowed: Record<string, string[]>;
}

/** Whose variables: a job's (templates, launches), an inventory's or its groups', or a host's. */
export type VarsOf = "job" | "inventory" | "host";

// GET /api/variables/reserved, loaded once per page load for each.
const NONE: Reserved = { names: new Set(), allowed: {} };
const reserved: Partial<Record<VarsOf, Reserved>> = {};
const loading: Partial<Record<VarsOf, Promise<void>>> = {};

/** Loads the reserved variables once; the field re-checks when they're there. */
function useReserved(of: VarsOf): Reserved {
  const [, loaded] = useState(0);
  useEffect(() => {
    loading[of] ??= api
      .get<{ names: string[]; allowed: Record<string, string[]> }>(`/variables/reserved?of=${of}`)
      .then(
        (r) => {
          reserved[of] = { names: new Set(r.names), allowed: r.allowed };
        },
        () => {
          delete loading[of];
        },
      );
    let live = true;
    void loading[of].then(() => {
      if (live) loaded((n) => n + 1);
    });
    return () => {
      live = false;
    };
  }, [of]);
  return reserved[of] ?? NONE;
}

const oneOf = (values: string[]) =>
  values.length > 1 ? `${values.slice(0, -1).join(", ")} or ${values.at(-1)}` : values[0];

const PRIORITY = "ansible_group_priority";

/** Ansible's !vault (an encrypted value) and !unsafe (a text that's no template), read into what JSON holds for them. */
const VAULT_TAGS = [
  { tag: "!vault", resolve: (text: string) => ({ __ansible_vault: text }) },
  { tag: "!unsafe", resolve: (text: string) => ({ __ansible_unsafe: text }) },
];

/** Variables without the !unsafe marks ansible-core puts on all that plugins report: for reading, not for saving. */
export function plainVars<T>(value: T): T {
  if (Array.isArray(value)) return value.map(plainVars) as T;
  if (value && typeof value === "object") {
    const text = (value as Record<string, unknown>).__ansible_unsafe;
    if (Object.keys(value).length === 1 && typeof text === "string") return text as T;
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, plainVars(v)])) as T;
  }
  return value;
}

/** Encrypted values as `!vault |` blocks for stringify, everything else as it is. */
function withVaultTags(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(withVaultTags);
  if (value && typeof value === "object") {
    const keys = Object.keys(value);
    const cipher = (value as Record<string, unknown>).__ansible_vault;
    if (keys.length === 1 && typeof cipher === "string") {
      const node = new Scalar(cipher);
      node.tag = "!vault";
      node.type = "BLOCK_LITERAL";
      return node;
    }
    const text = (value as Record<string, unknown>).__ansible_unsafe;
    if (keys.length === 1 && typeof text === "string") {
      const node = new Scalar(text);
      node.tag = "!unsafe";
      return node;
    }
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, withVaultTags(v)]));
  }
  return value;
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** Checks text as the field does. */
export function checkVars(
  text: string,
  { names, allowed }: Reserved = reserved.job ?? NONE,
): VarsCheck {
  if (!text.trim()) return { vars: {}, error: null, warnings: [] };
  const lines = text.split("\n");
  const at = (line: number, col: number | undefined, message: string): VarsProblem => ({
    line,
    col,
    message,
    text: lines[line - 1],
  });
  const counter = new LineCounter();
  const doc = parseDocument(text, {
    uniqueKeys: true,
    prettyErrors: true,
    lineCounter: counter,
    customTags: VAULT_TAGS,
  });
  const err = doc.errors[0];
  if (err) {
    const pos = err.linePos?.[0];
    const message =
      HINTS[err.code] ?? err.message.split("\n")[0]!.replace(/ at line \d+, column \d+:?$/, ".");
    return { vars: null, error: at(pos?.line ?? 1, pos?.col, message), warnings: [] };
  }
  const value: unknown = doc.toJS();
  if (value === null || value === undefined) return { vars: {}, error: null, warnings: [] };
  if (typeof value !== "object" || Array.isArray(value) || !isMap(doc.contents)) {
    return {
      vars: null,
      error: at(1, 1, "Variables are a mapping: one name: value per line."),
      warnings: [],
    };
  }
  const lineOf = (offset: number | undefined) =>
    offset === undefined ? 1 : counter.linePos(offset).line;
  for (const item of doc.contents.items) {
    const name = isScalar(item.key) ? String(item.key.value) : "";
    const value = isScalar(item.value) ? item.value.value : undefined;
    if (names.has(name) && !allowed[name]?.includes(String(value))) {
      return {
        vars: null,
        warnings: [],
        error: at(
          lineOf(item.key && isScalar(item.key) ? item.key.range?.[0] : undefined),
          undefined,
          name === PRIORITY
            ? `${name} is a group's Priority field: set it there, not as a variable.`
            : allowed[name]
              ? `${name} can only be ${oneOf(allowed[name])} here: Glodrik sets the others through credentials and gateways.`
              : `${name} is set by Glodrik through credentials and gateways: remove it.`,
        ),
      };
    }
  }
  const warnings: VarsProblem[] = [];
  visit(doc, {
    Scalar(key, node) {
      if (key === "key" || node.type !== "PLAIN" || node.tag) return;
      const src = node.source ?? String(node.value);
      const line = lineOf(node.range?.[0]);
      if (typeof node.value === "string" && /^(yes|no|on|off|y|n)$/i.test(src)) {
        warnings.push(
          at(
            line,
            undefined,
            `${src} is text here, not a boolean: write true or false, or quote it to keep the text.`,
          ),
        );
      } else if (typeof node.value === "number" && /^[-+]?\d+\.\d*0$/.test(src)) {
        warnings.push(
          at(
            line,
            undefined,
            `${src} becomes the number ${node.value}: quote it ("${src}") to keep it as written.`,
          ),
        );
      } else if (typeof node.value === "number" && /^0\d+$/.test(src)) {
        warnings.push(
          at(
            line,
            undefined,
            `${src} becomes the number ${node.value}, not an octal mode: quote it ("${src}").`,
          ),
        );
      }
    },
  });
  return { vars: value as Record<string, unknown>, error: null, warnings };
}

/** The mapping in text, or null if it can't be saved. */
export const parseVars = (text: string, of: VarsOf = "job") =>
  checkVars(text, reserved[of] ?? NONE).vars;

/** Variables as the field and views show them: YAML, empty for none. Strings YAML 1.1 (Ansible's own files) would
 * read differently, such as yes, on or 2026-11-24, are quoted, so what Glodrik writes means the same to everyone. */
export const varsText = (vars: Record<string, unknown> | undefined | null) =>
  vars && Object.keys(vars).length
    ? stringify(withVaultTags(vars), { lineWidth: 0, compat: "yaml-1.1" })
    : "";

/** One value as YAML, the way varsText writes it: a scalar on one line, lists and mappings as blocks. */
export const yamlValue = (value: unknown) =>
  stringify(withVaultTags(value), { lineWidth: 0, compat: "yaml-1.1" }).trimEnd();

/** "Line 3, column 1" and the line itself, tabs shown. */
function Where({ p }: { p: VarsProblem }) {
  return (
    <>
      <strong>
        Line {p.line}
        {p.col ? `, column ${p.col}` : ""}:
      </strong>{" "}
      {p.message}
      {p.text !== undefined && p.text.trim() && (
        <span className="glodrik-vars-line glodrik-mono">
          {" "}
          {p.line} │ {p.text.replace(/\t/g, "→   ")}
        </span>
      )}
    </>
  );
}

export function VarsField({
  id,
  value,
  onChange,
  disabled,
  rows = 6,
  help,
  placeholder = "",
  label = "Variables",
  of = "job",
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  disabled?: boolean;
  rows?: number;
  help?: React.ReactNode;
  placeholder?: string;
  /** The field's accessible name (it sits under a card's title, not a label). */
  label?: string;
  of?: VarsOf;
}) {
  const names = useReserved(of);
  const check = disabled ? null : checkVars(value, names);
  const count = check?.vars ? Object.keys(check.vars).length : 0;
  return (
    <>
      <TextArea
        id={id}
        value={value}
        onChange={(_e, v) => onChange(v)}
        rows={rows}
        isDisabled={disabled}
        className="glodrik-mono"
        placeholder={placeholder}
        validated={check?.error ? "error" : check?.warnings.length ? "warning" : "default"}
        resizeOrientation="vertical"
        spellCheck={false}
        aria-label={label}
        aria-describedby={`${id}-check`}
      />
      <FormHelperText>
        <HelperText id={`${id}-check`} isLiveRegion>
          {check?.error && (
            <HelperTextItem variant="error">
              <Where p={check.error} />
            </HelperTextItem>
          )}
          {check?.warnings.map((w) => (
            <HelperTextItem key={`${w.line}-${w.message}`} variant="warning">
              <Where p={w} />
            </HelperTextItem>
          ))}
          {check && !check.error && value.trim() && (
            <HelperTextItem variant="success">
              Valid YAML · {plural(count, "variable", "variables")}
            </HelperTextItem>
          )}
          <HelperTextItem>
            {help ?? "YAML. Not secret: shown to everyone who can see it."}
          </HelperTextItem>
        </HelperText>
      </FormHelperText>
    </>
  );
}

/** Variables shown read-only, as YAML. */
export function VarsView({ vars }: { vars: Record<string, unknown> }) {
  return (
    <CodeBlock>
      <CodeBlockCode>{varsText(plainVars(vars)).trimEnd()}</CodeBlockCode>
    </CodeBlock>
  );
}
