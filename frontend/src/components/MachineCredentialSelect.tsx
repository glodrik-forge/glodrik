// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The one select for a machine credential (hosts, groups, templates, team and organization defaults): the
// organization's machine credentials the user and the object's owner may use, plus the one set now (kept choosable without use).
// Those the user may use but the owner may not are shown greyed out, with why.

import { type Credential, can } from "../api";
import type { Owners } from "../owners";
import { credentialOption } from "./CredentialIcon";
import { MenuSelect, type NoneChoice, noneOption } from "./FormCard";

export function MachineCredentialSelect({
  id,
  creds,
  value,
  current,
  onChange,
  owners,
  owner,
  none,
  isDisabled,
  label,
}: {
  id: string;
  creds: Credential[] | undefined;
  value: string;
  current?: string | null;
  onChange: (v: string) => void;
  owners: Owners;
  /** Whose the object is (a team's id, null: the organization's): only what it may use is offered (usableBy). */
  owner: string | null | undefined;
  /** What "none" means here, e.g. "None: from its groups, the template, team or organization", or the default that
   * applies then with its badge; undefined: no none. */
  none: NoneChoice | undefined;
  isDisabled?: boolean;
  /** An accessible name, where the select has no form label. */
  label?: string;
}) {
  const ssh = (creds ?? []).filter((c) => c.kind === "ssh" && (can(c, "use") || c.id === current));
  return (
    <MenuSelect
      id={id}
      value={value}
      onChange={onChange}
      isDisabled={isDisabled}
      ariaLabel={label}
      options={[
        ...(none === undefined ? [] : [noneOption(none)]),
        ...ssh.map((c) =>
          credentialOption(
            c,
            c.name,
            c.id === current ? undefined : owners.whyNot(c, owner),
            owners.ownerTag(c),
          ),
        ),
        ...(value && !ssh.some((c) => c.id === value)
          ? [{ value, label: "A credential not visible to you" }]
          : []),
      ]}
    />
  );
}
