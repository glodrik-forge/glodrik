// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, type Organization } from "./api";

/**
 * The organization the UI shows. Organizations are isolated, so pages show one at a time; the choice
 * is remembered in this browser (localStorage), falling back to the first one the user belongs to.
 * Within it, optionally a team: new objects belong to it unless changed in their form (owners.ts chosenTeam).
 */
export interface OrgState {
  orgs: Organization[];
  current: Organization | null;
  select: (id: string) => void;
  /** The chosen team's id, if one is chosen in the current organization. */
  team: string | null;
  selectTeam: (id: string | null) => void;
  /** Loads the organizations again, and their teams (useOwners): after a change to either. */
  reload: () => void;
  /** Counts the reloads. */
  version: number;
  loaded: boolean;
}

const KEY = "glodrik.organization";
const TEAM_KEY = "glodrik.team";
const remembered = () => {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
};
/** "<organization id>:<team id>": a team belongs to the organization it was chosen in. */
const rememberedTeam = () => {
  try {
    return localStorage.getItem(TEAM_KEY);
  } catch {
    return null;
  }
};

export const OrgContext = createContext<OrgState>({
  orgs: [],
  current: null,
  select: () => undefined,
  team: null,
  selectTeam: () => undefined,
  reload: () => undefined,
  version: 0,
  loaded: false,
});

export function useOrg(): OrgState {
  return useContext(OrgContext);
}

export function OrgProvider({ children }: { children: React.ReactNode }) {
  const [orgs, setOrgs] = useState<Organization[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [selected, setSelected] = useState<string | null>(remembered);
  const [teamChoice, setTeamChoice] = useState<string | null>(rememberedTeam);
  const [tick, setTick] = useState(0);
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  useEffect(() => {
    const ctl = new AbortController();
    api.get<Organization[]>("/organizations", ctl.signal).then(
      (o) => {
        setOrgs(o);
        setLoaded(true);
      },
      () => setLoaded(true),
    );
    return () => ctl.abort();
  }, [tick]);
  const select = useCallback((id: string) => {
    setSelected(id);
    try {
      localStorage.setItem(KEY, id);
    } catch {
      /* only for this page then */
    }
  }, []);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  const current = orgs.find((o) => o.id === selected) ?? orgs[0] ?? null;
  const selectTeam = useCallback(
    (id: string | null) => {
      if (!current) return;
      const v = id ? `${current.id}:${id}` : null;
      setTeamChoice(v);
      try {
        if (v) localStorage.setItem(TEAM_KEY, v);
        else localStorage.removeItem(TEAM_KEY);
      } catch {
        /* this page only */
      }
    },
    [current],
  );
  const [teamOrg, teamId] = (teamChoice ?? "").split(":");
  const team = current && teamOrg === current.id && teamId ? teamId : null;
  const value = useMemo(
    () => ({ orgs, loaded, select, reload, version: tick, current, team, selectTeam }),
    [orgs, loaded, select, reload, tick, current, team, selectTeam],
  );
  return <OrgContext.Provider value={value}>{children}</OrgContext.Provider>;
}
