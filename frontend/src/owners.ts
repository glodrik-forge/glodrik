// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { useMemo } from "react";
import { api, can, type Organization, type Owned, type Team, usableBy } from "./api";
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
  /** The owner as a menu choice's tag (MenuOption badge): "Linux", or the organization's name for its own. */
  ownerTag: (o: Owned) => string;
  /** An object in running text: "Production · Linux", its label and ownerTag. */
  ownedLabel: (label: string, o: Owned) => string;
  /** The tag of a default that applies when nothing is chosen, by where it comes from: "from Linux", "from Acme",
   * "Built in". */
  inheritedTag: (
    from: "team" | "organization" | "built_in",
    team?: string | null,
    /** Without one: the team's organization, else the current one. */
    org?: string,
  ) => string;
  /** The team chosen in the sidebar, if the user may create in it: new objects' owner. */
  chosenTeam: string | null;
  /** False while the teams are loading. */
  loaded: boolean;
  /** Whether the chosen team owns an object or may use it: its own, the whole organization's and those shared with
   * it (everything while none is chosen). Lists show only these. */
  inTeam: (o: Ownable) => boolean;
  /** Why an object owned by owner (a team's id, null: the organization's) may not use o (usableBy); undefined if
   * it may. Menus show such choices greyed out with this. */
  whyNot: (o: Ownable, owner: string | null | undefined) => string | undefined;
  /** The teams lists and trees show: the chosen one, or all. */
  listTeams: Team[];
}

interface Ownable {
  team_id?: string | null;
  shared_team_ids?: string[];
}

/** Owners.whyNot, for places without the teams: the organization's own (owner null) needs no team label. */
export function whyNot(
  o: Ownable,
  owner: string | null | undefined,
  teamLabel: (id: string) => string = (id) => id,
): string | undefined {
  if (usableBy({ ...o, team_id: o.team_id ?? null }, owner)) return undefined;
  return owner ? `Not shared with team ${teamLabel(owner)}` : "Not shared with whole organization";
}

const byName = (a: { name: string }, b: { name: string }) =>
  a.name.localeCompare(b.name, undefined, { sensitivity: "base", numeric: true });

export function makeOwners(
  organizations: Organization[],
  teams: Team[],
  error: string | null = null,
  chosen: string | null = null,
  loaded = true,
): Owners {
  const orgs = new Map(organizations.map((o) => [o.id, o]));
  const byId = new Map(teams.map((t) => [t.id, t]));
  const several = organizations.length > 1;
  const orgName = (id: string) => orgs.get(id)?.name ?? "?";
  const sorted = [...teams].sort(
    (a, b) =>
      byName({ name: orgName(a.organization_id) }, { name: orgName(b.organization_id) }) ||
      byName(a, b),
  );
  const teamLabel = (id: string | null | undefined) => {
    const t = id ? byId.get(id) : undefined;
    if (!t) return "";
    return several ? `${orgName(t.organization_id)} / ${t.name}` : t.name;
  };
  const ownerTag = (o: Owned) => (o.team_id ? teamLabel(o.team_id) : orgName(o.organization_id));
  const picked = chosen && byId.has(chosen) && can(byId.get(chosen)!, "edit") ? chosen : null;
  return {
    organizations: [...organizations].sort(byName),
    teams: sorted,
    error,
    team: (id) => (id ? byId.get(id) : undefined),
    teamLabel,
    ownerLabel: (o) =>
      o.team_id ? teamLabel(o.team_id) : `${orgName(o.organization_id)} (organization)`,
    ownerTag,
    ownedLabel: (label, o) => `${label} · ${ownerTag(o)}`,
    inheritedTag: (from, team, org) => {
      if (from === "built_in") return "Built in";
      if (from === "team") return `from ${teamLabel(team)}`;
      return `from ${orgName(org ?? (team && byId.get(team)?.organization_id) ?? organizations[0]?.id ?? "")}`;
    },
    chosenTeam: picked,
    loaded,
    inTeam: (o) => !picked || usableBy({ ...o, team_id: o.team_id ?? null }, picked),
    whyNot: (o, owner) => whyNot(o, owner, teamLabel),
    listTeams: picked ? sorted.filter((t) => t.id === picked) : sorted,
  };
}

/** The current organization (see org.tsx), its teams the user can see and the team chosen in the sidebar. */
export function useOwners(): Owners {
  const { current, team, version } = useOrg();
  // With the organization they're of: while another one's load, the last ones don't count as loaded.
  const teams = useLoad<{ org: string | null; list: Team[] }>(
    (s) =>
      current
        ? api
            .get<Team[]>(`/teams?organization=${current.id}`, s)
            .then((list) => ({ org: current.id, list }))
        : Promise.resolve({ org: null, list: [] as Team[] }),
    [current?.id, version],
  );
  const list = teams.data && teams.data.org === (current?.id ?? null) ? teams.data.list : undefined;
  const loaded = list !== undefined || !!teams.error;
  return useMemo(
    () => makeOwners(current ? [current] : [], list ?? [], teams.error, team, loaded),
    [current, list, teams.error, team, loaded],
  );
}

/** A list's load with only what the chosen team owns or may use (owners.inTeam); owners null: unfiltered (an object's tab). */
export function useInTeam<T extends Ownable>(
  load: { data: T[] | undefined; error: string | null; reload: () => void },
  owners: Owners | null,
) {
  const { data, error, reload } = load;
  const inTeam = owners?.inTeam;
  const chosen = owners?.chosenTeam;
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  const shown = useMemo(() => (inTeam ? data?.filter(inTeam) : data), [data, chosen]);
  return { data: shown, error, reload };
}
