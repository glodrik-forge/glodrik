/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development, Vite serves the UI and forwards /api to the API process
// (SINDRI_API_URL, default http://127.0.0.1:8000, see sindri-deploy's
// dev/dev.py). In the container, nginx does the same.
const API = process.env.SINDRI_API_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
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
