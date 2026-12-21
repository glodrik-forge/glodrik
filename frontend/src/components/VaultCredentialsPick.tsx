// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Choosing vault credentials (docs: design/vault.md): a template's, an inventory source's, or a team's or an
 * organization's defaults. Each vault ID once; only those the user may use and the owner may refer to are offered.
 * With defaults (vaultDefaults): the team's and organization's defaults the jobs get besides, under the list. */
import { type Credential, can } from "../api";
import {
  type InheritedVault,
  inheritedVaults,
  type vaultDefaults,
  vaultIdOf,
} from "../credentials";
import type { Owners } from "../owners";
import { CredentialIcon, CredentialLink } from "./CredentialIcon";
import { Helper, SmallTag } from "./FormCard";
import { PickList } from "./PickList";

export function VaultCredentialsPick({
  id,
  creds,
  value,
  onChange,
  owners,
  ownerTeam,
  disabled,
  help,
  defaults,
  beside,
}: {
  id: string;
  creds?: Credential[];
  value: string[];
  onChange: (ids: string[]) => void;
  owners: Owners;
  /** The owner's team (null: the organization's own), as usableBy takes it. */
  ownerTeam: string | null | undefined;
  disabled?: boolean;
  help: React.ReactNode;
  defaults?: ReturnType<typeof vaultDefaults>;
  /** At the right of the add menu (PickList). */
  beside?: React.ReactNode;
}) {
  const vaults = (creds ?? []).filter((c) => c.kind === "vault");
  const byId = new Map(vaults.map((c) => [c.id, c]));
  const inherited = defaults ? inheritedVaults(value, defaults, byId) : [];
  const taken = new Set(
    value
      .map((x) => byId.get(x))
      .filter((c): c is Credential => !!c)
      .map(vaultIdOf),
  );
  const label = (c: Credential) => `${c.name}: ${vaultIdOf(c)}`;
  const also = inherited.map((v, i) => {
    const c = byId.get(v.id);
    return (
      <span key={v.id}>
        {i > 0 && ", "}
        {c ? label(c) : "one you can't see"}{" "}
        <SmallTag>{owners.inheritedTag(v.from, ownerTeam)}</SmallTag>
      </span>
    );
  });
  return (
    <>
      <PickList
        id={id}
        label="Vault credentials"
        columns={["Credential", "Vault ID"]}
        items={value.map((x) => {
          const c = byId.get(x);
          return {
            id: x,
            label: c ? c.name : "not visible to you",
            badge: c && owners.ownerTag(c),
            detail: c ? vaultIdOf(c) : undefined,
            icon: c && <CredentialIcon kind={c.kind} />,
          };
        })}
        options={vaults
          .filter((c) => !value.includes(c.id) && can(c, "use") && !taken.has(vaultIdOf(c)))
          .map((c) => ({
            id: c.id,
            label: label(c),
            badge: owners.ownerTag(c),
            icon: <CredentialIcon kind={c.kind} />,
            unavailable: owners.whyNot(c, ownerTeam),
          }))}
        onAdd={(x) => onChange([...value, x])}
        onRemove={(x) => onChange(value.filter((y) => y !== x))}
        disabled={disabled}
        help={help}
        beside={beside}
      />
      {also.length > 0 && <Helper>Defaults jobs also get: {also}</Helper>}
    </>
  );
}

/** Vault credentials as a page shows them: the own ones, then the defaults the jobs also get (inheritedVaults),
 * each saying whose default it is. */
export function VaultCredentialList({
  own,
  defaults,
  fromTag,
  creds,
  none = "None",
}: {
  own: string[];
  defaults?: ReturnType<typeof vaultDefaults>;
  /** Where an inherited one comes from, as its tag (Owners.inheritedTag). */
  fromTag?: (from: InheritedVault["from"]) => string;
  creds?: Credential[];
  none?: string;
}) {
  const byId = new Map((creds ?? []).filter((c) => c.kind === "vault").map((c) => [c.id, c]));
  const inherited = defaults ? inheritedVaults(own, defaults, byId) : [];
  if (!own.length && !inherited.length) return <span className="glodrik-muted">{none}</span>;
  const link = (id: string) => {
    const c = byId.get(id);
    return c ? (
      <CredentialLink c={c} />
    ) : (
      <span className="glodrik-muted">{creds ? "One you can't see" : "…"}</span>
    );
  };
  return (
    <div className="glodrik-card-list">
      {own.map((id) => (
        <span key={id}>{link(id)}</span>
      ))}
      {inherited.map((v) => (
        <span key={v.id}>
          {link(v.id)} <SmallTag>{fromTag ? fromTag(v.from) : `from the ${v.from}`}</SmallTag>
        </span>
      ))}
    </div>
  );
}
