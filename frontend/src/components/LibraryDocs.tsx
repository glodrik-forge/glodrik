// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A module's, plugin's or role's documentation as the import read it (ansible-doc's JSON, a role's README and
 * meta/argument_specs.yml), beside the Contents tab's list as a playbook opens beside a project's content: what it
 * does, its options, examples and return values. Ansible's markup (I(), C(), B(), U(), L(), M(), O(), V(), RV()) shows
 * as plain text with code where it's code. */
import { Button, Title } from "@patternfly/react-core";
import TimesIcon from "@patternfly/react-icons/dist/esm/icons/times-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { type ReactNode, useState } from "react";
import { api } from "../api";
import { KIND_ICONS, toneClass } from "../kindIcons";
import { CONTENT_TYPES } from "../library";
import { TILE_ICONS } from "../pages/ProjectContentCard";
import { inline, Markdown } from "./Markdown";
import { useLoad } from "./useLoad";
import "./event-details.css";
import "../pages/playbook-details.css";
import "../pages/library.css";

type Doc = Record<string, unknown>;
type Option = {
  description?: unknown;
  type?: string;
  required?: boolean;
  default?: unknown;
  choices?: unknown[];
  elements?: string;
  suboptions?: Record<string, Option>;
  options?: Record<string, Option>;
  returned?: string;
  sample?: unknown;
};

const CODE = /\b(?:C|V|O|RV|E)\(([^)]*)\)/g;
const PLAIN = /\b(?:I|B|U|M)\(([^)]*)\)|\bL\(([^,)]*),[^)]*\)/g;

/** Ansible's doc markup as nodes: C(x) as code, the rest as its text. */
export function ansibleText(text: string): ReactNode[] {
  const md = text.replace(CODE, (_m, x: string) => `\`${x}\``).replace(PLAIN, (_m, a, b) => a ?? b);
  return inline(md);
}

const paragraphs = (v: unknown): string[] =>
  Array.isArray(v) ? v.map(String) : v === undefined || v === null ? [] : [String(v)];

function Text({ value }: { value: unknown }) {
  return (
    <>
      {paragraphs(value).map((p, i) => (
        <p key={i}>{ansibleText(p)}</p>
      ))}
    </>
  );
}

const shown = (v: unknown) => (typeof v === "string" ? v : JSON.stringify(v));

function OptionRows({ options, depth = 0 }: { options: Record<string, Option>; depth?: number }) {
  return (
    <>
      {Object.entries(options)
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([name, o]) => {
          const sub = o.suboptions ?? o.options;
          return [
            <Tr key={`${depth}-${name}`}>
              <Td dataLabel="Option" className="glodrik-mono">
                <span style={{ paddingLeft: `${depth}rem` }}>{name}</span>
                {o.required && <span className="glodrik-required"> *</span>}
                <div className="glodrik-muted glodrik-small">
                  {o.type}
                  {o.elements ? ` of ${o.elements}` : ""}
                </div>
              </Td>
              <Td dataLabel="Description">
                <Text value={o.description} />
                {o.choices && (
                  <p className="glodrik-small">
                    Choices: <span className="glodrik-mono">{o.choices.map(shown).join(", ")}</span>
                  </p>
                )}
                {o.default !== undefined && o.default !== null && (
                  <p className="glodrik-small">
                    Default: <span className="glodrik-mono">{shown(o.default)}</span>
                  </p>
                )}
                {o.returned && <p className="glodrik-small">Returned: {o.returned}</p>}
              </Td>
            </Tr>,
            sub ? (
              <OptionRows key={`${depth}-${name}-sub`} options={sub} depth={depth + 1} />
            ) : null,
          ];
        })}
    </>
  );
}

function Options({ title, options }: { title: string; options?: Record<string, Option> }) {
  if (!options || !Object.keys(options).length) return null;
  return (
    <>
      <Title headingLevel="h3" size="md">
        {title}
      </Title>
      <Table aria-label={title} variant="compact" className="glodrik-docs-options">
        <Thead>
          <Tr>
            <Th width={30}>{title === "Return values" ? "Key" : "Option"}</Th>
            <Th>Description</Th>
          </Tr>
        </Thead>
        <Tbody>
          <OptionRows options={options} />
        </Tbody>
      </Table>
    </>
  );
}

export function ContentDocs({
  versionId,
  fqcn,
  item,
  standalone = false,
  onClose,
}: {
  versionId: string;
  fqcn: string;
  /** A standalone role: the item is the role itself, its name is the fqcn. */
  standalone?: boolean;
  item: { content_type: string; name: string; description: string };
  onClose: () => void;
}) {
  const docs = useLoad(
    (s) =>
      api.get<Doc>(
        `/collection-versions/${versionId}/docs/${encodeURIComponent(item.content_type)}/${encodeURIComponent(item.name)}`,
        s,
      ),
    [versionId, item.content_type, item.name],
  );
  const d = docs.data ?? {};
  const doc = (d.doc ?? {}) as Doc;
  const specs = (d.argument_specs ?? {}) as Record<string, Doc>;
  const entries = Object.keys(specs);
  // The entry point chosen, else main, else the first: the docs load after the first render.
  const [chosen, setEntry] = useState("");
  const entry = entries.includes(chosen)
    ? chosen
    : entries.includes("main")
      ? "main"
      : (entries[0] ?? "");
  const spec = specs[entry] ?? {};
  const Icon =
    item.content_type === "role"
      ? TILE_ICONS.roles
      : item.content_type === "playbook"
        ? TILE_ICONS.playbooks
        : KIND_ICONS.collection;
  const examples = typeof d.examples === "string" ? d.examples.trim() : "";
  return (
    <section className="glodrik-panel glodrik-event glodrik-playbook" aria-label="Documentation">
      <header className="glodrik-event-head">
        <Title headingLevel="h2" size="lg" className="glodrik-playbook-title">
          <Icon className={toneClass("library")} aria-hidden />
          <span className="glodrik-mono glodrik-break">
            {standalone ? fqcn : `${fqcn}.${item.name}`}
          </span>
        </Title>
        <Button
          variant="plain"
          aria-label="Close the documentation"
          icon={<TimesIcon />}
          onClick={onClose}
        />
      </header>
      <div className="glodrik-event-body glodrik-docs">
        <p className="glodrik-muted">
          {(CONTENT_TYPES[item.content_type] ?? item.content_type).replace(/s$/, "")}
          {doc.version_added ? ` · added in ${String(doc.version_added)}` : ""}
        </p>
        {docs.error && <p className="glodrik-danger-text">{docs.error}</p>}
        {docs.data && !Object.keys(d).length && (
          <p className="glodrik-muted">{item.description || "No documentation"}</p>
        )}
        {typeof d.readme === "string" && d.readme && <Markdown text={d.readme} />}
        {doc.short_description !== undefined && (
          <p className="glodrik-strong">{ansibleText(String(doc.short_description))}</p>
        )}
        <Text value={doc.description} />
        {doc.deprecated !== undefined && doc.deprecated !== null && (
          <p className="glodrik-danger-text">
            Deprecated: {ansibleText(shown((doc.deprecated as Doc).why ?? doc.deprecated))}
          </p>
        )}
        <Options title="Options" options={doc.options as Record<string, Option>} />
        {entries.length > 1 && (
          <p>
            Entry point:{" "}
            {entries.map((e) => (
              <Button
                key={e}
                variant={e === entry ? "secondary" : "link"}
                size="sm"
                onClick={() => setEntry(e)}
              >
                {e}
              </Button>
            ))}
          </p>
        )}
        {entries.length > 0 && (
          <>
            <Text value={spec.short_description ?? spec.description} />
            <Options title="Options" options={spec.options as Record<string, Option>} />
          </>
        )}
        <Text value={doc.notes} />
        {examples && (
          <>
            <Title headingLevel="h3" size="md">
              Examples
            </Title>
            <pre className="glodrik-docs-code">{examples}</pre>
          </>
        )}
        <Options title="Return values" options={d.return as Record<string, Option>} />
      </div>
    </section>
  );
}
