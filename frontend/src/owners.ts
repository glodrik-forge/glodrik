import { useMemo } from "react";
import { api, type Organization, type Owned, type Team } from "./api";
import { useLoad } from "./components/useLoad";
import { useOrg } from "./org";

export interface Owners {
  organizations: Organization[];
  /** Sorted by organization, then name. */
  teams: Team[];
  error: string | null;
  team: (id: string | null | undefined) => Team | undefined;
  /** "Linux", or "Acme / Linux" once there's more than one organization. */
  teamLabel: (id: string | null | undefined) => string;
  /** A team's label, or "Acme (organization)" for objects shared by the whole organization. */
  ownerLabel: (o: Owned) => string;
}

const byName = (a: { name: string }, b: { name: string }) =>
  a.name.localeCompare(b.name, undefined, { sensitivity: "base", numeric: true });

export function makeOwners(organizations: Organization[], teams: Team[], error: string | null = null): Owners {
  const orgs = new Map(organizations.map((o) => [o.id, o]));
  const byId = new Map(teams.map((t) => [t.id, t]));
  const several = organizations.length > 1;
  const orgName = (id: string) => orgs.get(id)?.name ?? "?";
  const sorted = [...teams].sort((a, b) => byName({ name: orgName(a.organization_id) }, { name: orgName(b.organization_id) })
    || byName(a, b));
  const teamLabel = (id: string | null | undefined) => {
    const t = id ? byId.get(id) : undefined;
    if (!t) return "";
    return several ? `${orgName(t.organization_id)} / ${t.name}` : t.name;
  };
  return {
    organizations: [...organizations].sort(byName),
    teams: sorted,
    error,
    team: (id) => (id ? byId.get(id) : undefined),
    teamLabel,
    ownerLabel: (o) => (o.team_id ? teamLabel(o.team_id) : `${orgName(o.organization_id)} (organization)`),
  };
}

/** The current organization (see org.tsx) and its teams the user can see. */
export function useOwners(): Owners {
  const { current } = useOrg();
  const teams = useLoad((s) => (current ? api.get<Team[]>(`/teams?organization=${current.id}`, s) : Promise.resolve([])),
    [current?.id]);
  return useMemo(() => makeOwners(current ? [current] : [], teams.data ?? [], teams.error),
    [current, teams.data, teams.error]);
}
