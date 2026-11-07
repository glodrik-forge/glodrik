import { useContext } from "react";
import { panelUrl } from "../grafana";
import { MeContext } from "../me";

/** A Grafana panel in an iframe; Grafana draws its frame and title. Same origin, so it uses the Sindri session.
 * Only for system admins until Grafana is per organization. */
export function GrafanaPanel({ panel, vars, height = 240 }: {
  panel: { dashboard: string; id: number; title: string }; vars: Record<string, string>; height?: number;
}) {
  if (!useContext(MeContext)?.is_admin) return null;
  return (
    <iframe title={panel.title} src={panelUrl(panel, vars)} width="100%" height={height}
      style={{ border: 0, display: "block" }} loading="lazy" />
  );
}
