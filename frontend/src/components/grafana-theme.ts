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
    ${frame.dataset.legendPosition === "header" ? `
      /* A solo iframe is the containing viewport: keep the legend beside its title.
         On small screens it stays below the chart to leave the heading readable. */
      @media (min-width: 480px) {
        /* Layout containment would anchor fixed elements below the header. Retain size
           containment while letting the legend use the iframe viewport. */
        [data-testid="data-testid panel content"] { contain: size !important; }
        /* Grafana gives the chart the panel's height minus the legend box it measures, and draws no chart
           while that box measures 0: keep the box at 1px and move its content up. */
        [data-testid="data-testid viz-layout-legend"] {
          height: 1px !important;
          max-height: 1px !important;
          overflow: visible !important;
        }
        /* Grafana's own (later) styles make these relative and as high as the box: override. */
        [data-testid="data-testid viz-layout-legend"] > * {
          position: fixed !important;
          inset: 2px 16px auto auto !important;
          width: auto !important;
          height: auto !important;
          max-width: 65%;
          z-index: 2;
          background: ${surface};
        }
        [data-testid="data-testid viz-layout-legend"] > * > * { height: auto !important; overflow: visible !important; }
      }
    ` : ""}
  `;
  if (!style.isConnected) doc.head.append(style);
}
