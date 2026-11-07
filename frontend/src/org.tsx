import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, type Organization } from "./api";

/**
 * The organization the UI shows. Organizations are isolated, so pages show one at a time; the choice
 * is remembered in this browser (localStorage), falling back to the first one the user belongs to.
 */
export interface OrgState {
  orgs: Organization[];
  current: Organization | null;
  select: (id: string) => void;
  reload: () => void;
  loaded: boolean;
}

const KEY = "sindri.organization";
const remembered = () => { try { return localStorage.getItem(KEY); } catch { return null; } };

export const OrgContext = createContext<OrgState>({
  orgs: [], current: null, select: () => undefined, reload: () => undefined, loaded: false,
});

export function useOrg(): OrgState {
  return useContext(OrgContext);
}

/** The Grafana organization of a Sindri organization (default: the current one), or null if not synced. */
export function useGrafanaOrg(organizationId?: string | null): number | null {
  const { orgs, current } = useOrg();
  const org = organizationId ? orgs.find((o) => o.id === organizationId) : current;
  return org?.grafana_org_id ?? null;
}

export function OrgProvider({ children }: { children: React.ReactNode }) {
  const [orgs, setOrgs] = useState<Organization[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [selected, setSelected] = useState<string | null>(remembered);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const ctl = new AbortController();
    api.get<Organization[]>("/organizations", ctl.signal).then((o) => { setOrgs(o); setLoaded(true); },
      () => setLoaded(true));
    return () => ctl.abort();
  }, [tick]);
  const select = useCallback((id: string) => {
    setSelected(id);
    try { localStorage.setItem(KEY, id); } catch { /* only for this page then */ }
  }, []);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  const value = useMemo(() => ({
    orgs, loaded, select, reload,
    current: orgs.find((o) => o.id === selected) ?? orgs[0] ?? null,
  }), [orgs, loaded, selected, select, reload]);
  return <OrgContext.Provider value={value}>{children}</OrgContext.Provider>;
}
