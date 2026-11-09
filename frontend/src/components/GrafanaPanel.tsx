import { useNavigate } from "react-router";
import { styleGrafanaPanel } from "./grafana-theme";
import { GRAFANA, panelUrl } from "../grafana";
import { useTheme } from "../theme";

/** A link of the panel's into Sindri (its data links, e.g. a bar to its job runs): Sindri's path, else null. */
function sindriPath(href: string, base: string): string | null {
  const url = new URL(href, base);
  if (url.origin !== window.location.origin || url.pathname === GRAFANA || url.pathname.startsWith(`${GRAFANA}/`)) return null;
  return url.pathname + url.search + url.hash;
}

/** A Grafana panel in an iframe; Grafana draws its frame and title. Same origin, so it uses the Sindri session.
 * Links into Sindri open in Sindri's page, not in the iframe. Nothing while the organization has no Grafana
 * organization yet (orgId null). */
export function GrafanaPanel({ panel, orgId, vars, height = 240, from = "now-90d", to = "now", legendPosition = "bottom" }: {
  panel: { dashboard: string; id: number; title: string }; orgId: number | null; vars: Record<string, string>;
  height?: number; from?: string; to?: string; legendPosition?: "bottom" | "header";
}) {
  const { theme } = useTheme(); // Grafana draws the panel in Sindri's current theme
  const navigate = useNavigate();
  if (orgId === null) return null;
  const src = panelUrl(panel, orgId, vars, from, theme, to);

  function onLoad(frame: HTMLIFrameElement) {
    const win = frame.contentWindow;
    if (!win) return;
    // Something navigated the iframe itself into Sindri: show that in the page, the panel again in the iframe.
    const loaded = sindriPath(win.location.href, window.location.href);
    if (loaded) {
      win.location.replace(src);
      navigate(loaded);
      return;
    }
    styleGrafanaPanel(frame);
    const doc = frame.contentDocument!;
    doc.addEventListener("click", (e) => {
      const a = (e.target as Element | null)?.closest?.("a[href]");
      const path = a && sindriPath(a.getAttribute("href")!, doc.baseURI);
      if (!path || e.ctrlKey || e.metaKey || e.shiftKey || (e as MouseEvent).button !== 0) return;
      e.preventDefault();
      e.stopPropagation();
      navigate(path);
    }, true);
    // Grafana follows one-click data links with window.open.
    const open = win.open.bind(win);
    win.open = (url?: string | URL, target?: string, features?: string) => {
      const path = url !== undefined ? sindriPath(String(url), doc.baseURI) : null;
      if (!path) return open(url, target, features);
      navigate(path);
      return null;
    };
  }

  return (
    <iframe title={panel.title} src={src} width="100%" height={height}
      data-legend-position={legendPosition}
      onLoad={(event) => onLoad(event.currentTarget)}
      style={{ border: 0, display: "block", height }} /* PatternFly's base CSS sets iframes to height: auto */ loading="lazy" />
  );
}
