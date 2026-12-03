// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/// <reference types="vitest/config" />

import { execSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

// In development, Vite serves the UI and forwards /api to the API process
// (GLODRIK_API_URL, default http://127.0.0.1:8000, see
// dev/dev.py). In the container, nginx does the same.
const API = process.env.GLODRIK_API_URL ?? "http://127.0.0.1:8000";

/** The commit the UI was built from, for the About page; empty outside a git checkout. */
function commit(): string {
  try {
    return execSync("git rev-parse HEAD", { stdio: ["ignore", "pipe", "ignore"] })
      .toString()
      .trim();
  } catch {
    return "";
  }
}

interface ThirdParty {
  name: string;
  version: string;
  license: string;
  text: string;
}

/** The open source packages in the build, as the About page lists them (third-party-licenses.json) with their
 * license texts (third-party-licenses.txt), which their licenses ask to go with the code. Only what the bundle
 * holds, found by its modules' paths in node_modules. */
function thirdPartyLicenses(): Plugin {
  return {
    name: "glodrik-third-party-licenses",
    apply: "build",
    generateBundle() {
      const found = new Map<string, ThirdParty>();
      for (const id of this.getModuleIds()) {
        const dir = /^(.*\/node_modules\/(?:@[^/]+\/)?[^/]+)\//.exec(id)?.[1];
        if (!dir || found.has(dir)) continue;
        const pkg = JSON.parse(readFileSync(join(dir, "package.json"), "utf8"));
        // The license and, for Apache-2.0 packages, the NOTICE their license asks to pass on.
        const files = readdirSync(dir)
          .filter((f) => /^(licen[sc]e|copying|notice)(\.|-|$)/i.test(f))
          .sort();
        const license =
          typeof pkg.license === "string" ? pkg.license : (pkg.license?.type ?? "see its text");
        found.set(dir, {
          name: pkg.name,
          version: pkg.version,
          license,
          text: files.map((f) => readFileSync(join(dir, f), "utf8").trim()).join("\n\n"),
        });
      }
      const list = [
        ...new Map([...found.values()].map((p) => [`${p.name}@${p.version}`, p])).values(),
      ].sort((a, b) => a.name.localeCompare(b.name));
      this.emitFile({
        type: "asset",
        fileName: "third-party-licenses.json",
        source: JSON.stringify(
          list.map(({ name, version, license }) => ({ name, version, license })),
        ),
      });
      this.emitFile({
        type: "asset",
        fileName: "third-party-licenses.txt",
        source:
          list
            .map(
              (p) =>
                `${p.name} ${p.version} (${p.license})\n\n${p.text || `The package has no license file; its package.json states ${p.license}.`}`,
            )
            .join(`\n\n${"-".repeat(78)}\n\n`) + "\n",
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), thirdPartyLicenses()],
  // The UI's version (package.json), commit and build time, for the About page and the Topology page's Frontend row.
  define: {
    "import.meta.env.VITE_GLODRIK_VERSION": JSON.stringify(
      process.env.npm_package_version ?? "unknown",
    ),
    "import.meta.env.VITE_GLODRIK_COMMIT": JSON.stringify(process.env.GLODRIK_COMMIT ?? commit()),
    "import.meta.env.VITE_GLODRIK_BUILT": JSON.stringify(new Date().toISOString()),
  },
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
