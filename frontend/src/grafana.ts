// Links to Sindri's Grafana dashboards and panels (sindri-grafana), served
// under /grafana/ by the same origin: nginx in the container, Vite in development.
// Grafana logs users in through Sindri's session cookie, which the API sets when signing in (see api.ts).
// Each Sindri organization has its own Grafana organization (orgId; the API's grafana.py), whose
// data source only sees that organization.

export const GRAFANA = "/grafana";

export const DASHBOARDS = {
  overview: "sindri-overview",
  modules: "sindri-modules",
  templates: "sindri-templates",
  hosts: "sindri-hosts",
  job: "sindri-job",
} as const;

// Panels with fixed IDs for embedding; keep in sync with EMBEDDED in sindri-grafana's
// build.py (the system tests compare them).
export const PANELS = {
  hostResults: { dashboard: DASHBOARDS.hosts, id: 101, title: "Results over time" },
  hostDuration: { dashboard: DASHBOARDS.hosts, id: 102, title: "Duration per run" },
  templateDuration: { dashboard: DASHBOARDS.templates, id: 101, title: "Duration per run" },
  templateResults: { dashboard: DASHBOARDS.templates, id: 102, title: "Results per run" },
} as const;

type Vars = Record<string, string>;

function query(vars: Vars, extra: Record<string, string> = {}): string {
  const q = new URLSearchParams(extra);
  for (const [k, v] of Object.entries(vars)) q.set(`var-${k}`, v);
  return q.toString();
}

/** A whole dashboard in a Grafana organization, for opening in a new tab. */
export function dashboardUrl(uid: string, orgId: number, vars: Vars = {}, theme?: "dark" | "light"): string {
  return `${GRAFANA}/d/${uid}/${uid}?${query(vars, { orgId: String(orgId), ...(theme ? { theme } : {}) })}`;
}

/** One panel without Grafana's chrome or branding, for an iframe. */
export function panelUrl(panel: { dashboard: string; id: number }, orgId: number, vars: Vars, from = "now-90d",
                         theme: "dark" | "light" = "dark"): string {
  const q = query(vars, { orgId: String(orgId), panelId: String(panel.id), theme, from, to: "now" });
  return `${GRAFANA}/d-solo/${panel.dashboard}/${panel.dashboard}?${q}&hideLogo`;
}
