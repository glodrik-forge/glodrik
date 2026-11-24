// The one select for a machine credential (hosts, groups, templates, team and organization defaults): the
// organization's machine credentials the user may use, plus the one set now (kept choosable without use).
import { FormSelect, FormSelectOption } from "@patternfly/react-core";
import { can, type Credential } from "../api";
import type { Owners } from "../owners";

export function MachineCredentialSelect({ id, creds, value, current, onChange, owners, none, isDisabled, label }: {
  id: string; creds: Credential[] | undefined; value: string; current?: string | null; onChange: (v: string) => void;
  owners: Owners;
  /** What "none" means here, e.g. "None: from its groups, the template, team or organization". */
  none: string;
  isDisabled?: boolean;
  /** An accessible name, where the select has no form label. */
  label?: string;
}) {
  const ssh = (creds ?? []).filter((c) => c.kind === "ssh" && (can(c, "use") || c.id === current));
  return (
    <FormSelect id={id} value={value} onChange={(_e, v) => onChange(v)} isDisabled={isDisabled} aria-label={label}>
      <FormSelectOption value="" label={none} />
      {ssh.map((c) => <FormSelectOption key={c.id} value={c.id} label={`${c.name} (${owners.ownerLabel(c)})`} />)}
      {value && !ssh.some((c) => c.id === value) && <FormSelectOption value={value} label="A credential not visible to you" />}
    </FormSelect>
  );
}
