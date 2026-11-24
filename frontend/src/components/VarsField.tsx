/** Variables in forms and on pages (templates' extra variables, hosts, groups, an inventory's own) as YAML, the way
 * Ansible writes them. One editor and one view for all of them. The API stores and sends JSON; YAML 1.2's core
 * schema maps onto it (no dates, no custom tags), so what's typed is what's stored. */
import { CodeBlock, CodeBlockCode, TextArea } from "@patternfly/react-core";
import { parse, stringify } from "yaml";
import { Helper } from "./FormCard";

/** The mapping in text and, if it isn't one, why; empty text is {}. */
export function readVars(text: string): { vars: Record<string, unknown> | null; error: string | null } {
  if (!text.trim()) return { vars: {}, error: null };
  try {
    const parsed: unknown = parse(text, { uniqueKeys: true, prettyErrors: false });
    if (parsed === null || parsed === undefined) return { vars: {}, error: null };
    if (typeof parsed !== "object" || Array.isArray(parsed)) return { vars: null, error: "Must be a mapping (key: value)" };
    return { vars: parsed as Record<string, unknown>, error: null };
  } catch (e) {
    return { vars: null, error: e instanceof Error ? e.message.split("\n")[0]! : String(e) };
  }
}

/** The mapping in text, or null if it isn't one. */
export const parseVars = (text: string) => readVars(text).vars;

/** Variables as the field and views show them: YAML, empty for none. */
export const varsText = (vars: Record<string, unknown> | undefined | null) =>
  vars && Object.keys(vars).length ? stringify(vars, { lineWidth: 0 }) : "";

export function VarsField({ id, value, onChange, disabled, rows = 6, help, placeholder = "ntp_server: pool.ntp.org" }: {
  id: string; value: string; onChange: (v: string) => void; disabled?: boolean; rows?: number; help?: React.ReactNode;
  placeholder?: string;
}) {
  const { error } = readVars(value);
  return (
    <>
      <TextArea id={id} value={value} onChange={(_e, v) => onChange(v)} rows={rows} isDisabled={disabled}
        className="glodrik-mono" placeholder={placeholder} validated={error ? "error" : "default"}
        resizeOrientation="vertical" spellCheck={false} />
      <Helper>{error ?? help ?? "YAML. Not secret: shown to everyone who can see it."}</Helper>
    </>
  );
}

/** Variables shown read-only, as YAML. */
export function VarsView({ vars }: { vars: Record<string, unknown> }) {
  return <CodeBlock><CodeBlockCode>{varsText(vars).trimEnd()}</CodeBlockCode></CodeBlock>;
}
