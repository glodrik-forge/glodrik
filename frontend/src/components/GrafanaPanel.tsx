import { panelUrl } from "../grafana";

/** A Grafana panel in an iframe; Grafana draws its frame and title. Same origin, so it uses the Sindri session. */
export function GrafanaPanel({ panel, vars, height = 240 }: {
  panel: { dashboard: string; id: number; title: string }; vars: Record<string, string>; height?: number;
}) {
  return (
    <iframe title={panel.title} src={panelUrl(panel, vars)} width="100%" height={height}
      style={{ border: 0, display: "block" }} loading="lazy" />
  );
}
