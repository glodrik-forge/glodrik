/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development, Vite serves the UI and forwards /api to the API process
// (GLODRIK_API_URL, default http://127.0.0.1:8000, see
// deploy/dev/dev.py). In the container, nginx does the same.
const API = process.env.GLODRIK_API_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  // The UI's version (package.json), for the Topology page's Frontend row.
  define: { "import.meta.env.VITE_GLODRIK_VERSION": JSON.stringify(process.env.npm_package_version ?? "unknown") },
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api": { target: API, changeOrigin: false },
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
