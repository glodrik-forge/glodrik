/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development, Vite serves the UI and forwards /api to the API process
// (SINDRI_API_URL, default http://127.0.0.1:8000). In the container, nginx
// does the same.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: { "/api": { target: process.env.SINDRI_API_URL ?? "http://127.0.0.1:8000", changeOrigin: false } },
  },
  // PatternFly is most of the bundle; splitting it buys little for an admin UI.
  build: { chunkSizeWarningLimit: 1500 },
  test: { environment: "jsdom" },
});
