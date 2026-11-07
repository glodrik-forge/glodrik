import { panelUrl } from "../grafana";

/** A Grafana panel in an iframe; Grafana draws its frame and title. Same origin, so it uses the Sindri session.
 * Nothing while the organization has no Grafana organization yet (orgId null). */
export function GrafanaPanel({ panel, orgId, vars, height = 240 }: {
  panel: { dashboard: string; id: number; title: string }; orgId: number | null; vars: Record<string, string>;
  height?: number;
}) {
  if (orgId === null) return null;
  return (
    <iframe title={panel.title} src={panelUrl(panel, orgId, vars)} width="100%" height={height}
      style={{ border: 0, display: "block" }} loading="lazy" />
  );
}
