import interFont from "@fontsource-variable/inter/files/inter-latin-wght-normal.woff2?url";

/** Embedded Grafana is same-origin, but its document doesn't inherit Sindri's tokens.
 * Apply the shared palette and typography to every embedded panel, including host charts.
 * Keep selectors on Grafana's semantic elements/test IDs, not generated CSS class names. */
export function styleGrafanaPanel(frame: HTMLIFrameElement): void {
  const doc = frame.contentDocument;
  if (!doc) return;
  const tokens = getComputedStyle(frame);
  const surface = tokens.getPropertyValue("--sindri-surface").trim();
  const text = tokens.getPropertyValue("--sindri-text").trim();
  const fontUrl = new URL(interFont, window.location.href).href;
  const style = doc.getElementById("sindri-panel-theme") ?? doc.createElement("style");
  style.id = "sindri-panel-theme";
  style.textContent = `
    @font-face {
      font-family: "Sindri Inter";
      src: url("${fontUrl}") format("woff2");
      font-weight: 100 900;
      font-display: swap;
    }
    html, body { background: ${surface} !important; color: ${text}; font-family: "Sindri Inter", sans-serif; }
    [data-testid^="data-testid Panel header"] {
      background: ${surface} !important;
      border: 0 !important;
      border-radius: 0 !important;
      box-shadow: none !important;
    }
    [data-testid="data-testid header-container"] h2 {
      font-family: "Sindri Inter", sans-serif !important;
      color: ${text};
      font-size: 16px;
      font-weight: 600;
    }
    [data-testid="data-testid panel content"] { background: ${surface}; }
  `;
  if (!style.isConnected) doc.head.append(style);
}
