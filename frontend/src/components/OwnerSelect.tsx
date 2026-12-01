// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { useEffect, useState } from "react";
import { FormSelect, FormSelectOption } from "@patternfly/react-core";
import { MenuSelect } from "./FormCard";
import { can, type Owned } from "../api";
import type { Owners } from "../owners";

/** The value of an owner: "team:<id>" or "org:<id>". */
export type OwnerValue = string;

export const ownerValue = (o: { organization_id: string; team_id: string | null }): OwnerValue =>
  o.team_id ? `team:${o.team_id}` : `org:${o.organization_id}`;

/** The owner's team for usableBy: its id, null for the organization, undefined while none is chosen. */
export const ownerTeam = (v: OwnerValue): string | null | undefined =>
  (v.startsWith("team:") ? v.slice(5) : v.startsWith("org:") ? null : undefined);

/** The request fields for an owner value. */
export function ownerFields(v: OwnerValue): { team_id: string | null; organization_id?: string } {
  const [kind, id] = v.split(":");
  return kind === "team" ? { team_id: id } : { team_id: null, organization_id: id };
}

/** A new object's owner: the team chosen in the sidebar, else the only place the user may create in, else none. */
export function defaultOwner(owners: Owners): OwnerValue {
  if (!owners.loaded) return "";
  if (owners.chosenTeam) return `team:${owners.chosenTeam}`;
  const places = [...owners.teams.filter((t) => can(t, "edit")).map((t) => `team:${t.id}`),
    ...owners.organizations.filter((o) => can(o, "edit")).map((o) => `org:${o.id}`)];
  return places.length === 1 ? places[0]! : "";
}

/** A form's owner: the object's, or for a new one defaultOwner, filled in once the teams have loaded. */
export function useOwner(owners: Owners, existing?: Owned | null): [OwnerValue, (v: OwnerValue) => void] {
  const [owner, setOwner] = useState(existing ? ownerValue(existing) : "");
  const fallback = existing ? "" : defaultOwner(owners);
  useEffect(() => { if (!owner && fallback) setOwner(fallback); }, [owner, fallback]);
  return [owner, setOwner];
}

/** Teams and organizations the user may create in (edit), plus the current owner. */
export function OwnerSelect({ id, owners, value, onChange, menu }: {
  id: string; owners: Owners; value: OwnerValue; onChange: (v: OwnerValue) => void;
  /** Glodrik's own menu (MenuSelect) instead of the browser's, as on the blueprint form. */
  menu?: boolean;
}) {
  const orgs = owners.organizations.filter((o) => can(o, "edit") || `org:${o.id}` === value);
  const teams = owners.teams.filter((t) => can(t, "edit") || `team:${t.id}` === value);
  if (menu) {
    return <MenuSelect id={id} value={value} onChange={onChange} placeholder="Select a team" options={[
      ...teams.map((t) => ({ value: `team:${t.id}`, label: owners.teamLabel(t.id) })),
      ...orgs.map((o) => ({ value: `org:${o.id}`, label: `${o.name} (whole organization)` })),
    ]} />;
  }
  return (
    <FormSelect id={id} value={value} onChange={(_e, v) => onChange(v)} isRequired>
      <FormSelectOption value="" label="Select a team" isPlaceholder />
      {teams.map((t) => <FormSelectOption key={t.id} value={`team:${t.id}`} label={owners.teamLabel(t.id)} />)}
      {orgs.map((o) => (
        <FormSelectOption key={o.id} value={`org:${o.id}`} label={`${o.name} (whole organization)`} />
      ))}
    </FormSelect>
  );
}
