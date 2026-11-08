/// <reference types="vitest/config" />
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

// In development, Vite serves the UI and forwards /api to the API process
// (SINDRI_API_URL, default http://127.0.0.1:8000) and /grafana to Grafana
// (the origin of SINDRI_GRAFANA_URL, default http://127.0.0.1:3000, see
// sindri-deploy's dev/dev.py). In the container, nginx does the same.
const API = process.env.SINDRI_API_URL ?? "http://127.0.0.1:8000";
const GRAFANA = new URL(process.env.SINDRI_GRAFANA_URL ?? "http://127.0.0.1:3000").origin;

/**
 * Like nginx's auth_request in the container: /grafana only with a valid Sindri session, whose
 * user goes to Grafana's auth proxy in X-WEBAUTH-USER (any such header from the browser is dropped).
 * Pages without a session go to the sign-in; other requests get the API's 401 or 403.
 * Grafana Live's WebSocket bypasses this, so live updates don't work in development.
 */
function grafanaAuth(): Plugin {
  return {
    name: "sindri-grafana-auth",
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        if (!req.url?.startsWith("/grafana")) return next();
        delete req.headers["x-webauth-user"];
        try {
          const r = await fetch(`${API}/api/session/check`, { headers: { cookie: req.headers.cookie ?? "" } });
          const user = r.status === 204 ? r.headers.get("x-sindri-user") : null;
          if (user) {
            req.headers["x-webauth-user"] = user;
            return next();
          }
          if ((req.headers.accept ?? "").includes("text/html")) {
            res.writeHead(302, { Location: "/" });
          } else {
            res.writeHead(r.status === 403 ? 403 : 401);
          }
          res.end();
        } catch {
          res.writeHead(502);
          res.end();
        }
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), grafanaAuth()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api": { target: API, changeOrigin: false },
      "/grafana": { target: GRAFANA, changeOrigin: false, ws: true },
    },
  },
  // PatternFly is most of the bundle; splitting it buys little for an admin UI.
  build: {
    chunkSizeWarningLimit: 1500,
    // Fonts as files, never inlined as data: URLs, which the page's Content-Security-Policy refuses.
    assetsInlineLimit: (file) => (/\.woff2?$/.test(file) ? false : undefined),
  },
  test: { environment: "jsdom" },
});
