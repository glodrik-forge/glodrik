/** Variables in a form (templates' extra variables, hosts, groups, an inventory's own): a JSON object in a text
 * area, checked as it's typed. One editor for all of them, so they change together (YAML, say). */
import { TextArea } from "@patternfly/react-core";
import { Helper } from "./FormCard";

/** The object in text, or null if it isn't a JSON object; empty text is {}. */
export function parseVars(text: string): Record<string, unknown> | null {
  try {
    const parsed = text.trim() ? JSON.parse(text) : {};
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

/** Variables as the field shows them: empty for none. */
export const varsText = (vars: Record<string, unknown> | undefined | null) =>
  vars && Object.keys(vars).length ? JSON.stringify(vars, null, 2) : "";

export function VarsField({ id, value, onChange, disabled, rows = 6, help, placeholder = '{"ntp_server": "pool.ntp.org"}' }: {
  id: string; value: string; onChange: (v: string) => void; disabled?: boolean; rows?: number; help?: React.ReactNode;
  placeholder?: string;
}) {
  const bad = parseVars(value) === null;
  return (
    <>
      <TextArea id={id} value={value} onChange={(_e, v) => onChange(v)} rows={rows} isDisabled={disabled}
        className="glodrik-mono" placeholder={placeholder} validated={bad ? "error" : "default"}
        resizeOrientation="vertical" />
      <Helper>{bad ? "Must be a JSON object" : help ?? "JSON. Not secret: shown to everyone who can see it."}</Helper>
    </>
  );
}
