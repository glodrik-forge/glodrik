// The one select for a machine credential (hosts, groups, templates, team and organization defaults): the
// organization's machine credentials the user and the object's owner may use, plus the one set now (kept choosable without use).
import { FormSelect, FormSelectOption } from "@patternfly/react-core";
import { can, usableBy, type Credential } from "../api";
import type { Owners } from "../owners";

export function MachineCredentialSelect({ id, creds, value, current, onChange, owners, owner, none, isDisabled, label }: {
  id: string; creds: Credential[] | undefined; value: string; current?: string | null; onChange: (v: string) => void;
  owners: Owners;
  /** Whose the object is (a team's id, null: the organization's): only what it may use is offered (usableBy). */
  owner: string | null | undefined;
  /** What "none" means here, e.g. "None: from its groups, the template, team or organization". */
  none: string;
  isDisabled?: boolean;
  /** An accessible name, where the select has no form label. */
  label?: string;
}) {
  const ssh = (creds ?? []).filter((c) => c.kind === "ssh" && ((can(c, "use") && usableBy(c, owner)) || c.id === current));
  return (
    <FormSelect id={id} value={value} onChange={(_e, v) => onChange(v)} isDisabled={isDisabled} aria-label={label}>
      <FormSelectOption value="" label={none} />
      {ssh.map((c) => <FormSelectOption key={c.id} value={c.id} label={`${c.name} (${owners.ownerLabel(c)})`} />)}
      {value && !ssh.some((c) => c.id === value) && <FormSelectOption value={value} label="A credential not visible to you" />}
    </FormSelect>
  );
}
