// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The Library's logic for its pages (docs: design/library.md): versions in order, labels, what to copy to install,
 * and the remote sources' collections as lines. */
import type { CollectionVersion, RemoteCollection, VersionSource, VersionState } from "./api";

export const STATE_LABELS: Record<VersionState, string> = {
  importing: "Importing",
  ok: "Imported",
  failed: "Failed",
};

export const SOURCE_LABELS: Record<VersionSource, string> = {
  publish: "Published",
  upload: "Uploaded",
  sync: "Synced",
};

/** How a version came: "Published by alice", "Synced from Galaxy". */
export function sourceText(v: CollectionVersion): string {
  if (v.source === "sync") return `Synced from ${v.remote_source_name ?? "a deleted source"}`;
  return `${SOURCE_LABELS[v.source]}${v.published_by ? ` by ${v.published_by}` : ""}`;
}

const SEMVER = /^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$/;

/** Sorts semantic versions as Galaxy does: 1.0.0-rc.1 < 1.0.0 < 1.10.0. */
export function compareVersions(a: string, b: string): number {
  const x = SEMVER.exec(a);
  const y = SEMVER.exec(b);
  if (!x || !y) return a.localeCompare(b);
  for (const i of [1, 2, 3]) {
    const d = Number(x[i]) - Number(y[i]);
    if (d) return d;
  }
  if (!x[4] || !y[4]) return x[4] ? -1 : y[4] ? 1 : 0;
  const p = x[4].split(".");
  const q = y[4].split(".");
  for (let i = 0; i < Math.max(p.length, q.length); i++) {
    if (p[i] === undefined) return -1;
    if (q[i] === undefined) return 1;
    const n = /^\d+$/.test(p[i]);
    const m = /^\d+$/.test(q[i]);
    if (n && m && Number(p[i]) !== Number(q[i])) return Number(p[i]) - Number(q[i]);
    if (n !== m) return n ? -1 : 1;
    if (p[i] !== q[i]) return p[i] < q[i] ? -1 : 1;
  }
  return 0;
}

/** The version a collection's page shows first: the highest imported, else the newest. */
export function defaultVersion(versions: CollectionVersion[]): CollectionVersion | undefined {
  const sorted = [...versions].sort((a, b) => compareVersions(b.version, a.version));
  return sorted.find((v) => v.state === "ok") ?? sorted[0];
}

/** The organization's Library URL, as ansible-galaxy takes it. */
export function libraryUrl(origin: string, organization: string): string {
  return `${origin.replace(/\/$/, "")}/api/library/${encodeURIComponent(organization)}/`;
}

/** ansible.cfg's Galaxy section for the Library; the token comes from ANSIBLE_GALAXY_SERVER_GLODRIK_TOKEN. */
export function ansibleCfg(url: string): string {
  return `[galaxy]\nserver_list = glodrik\n\n[galaxy_server.glodrik]\nurl = ${url}\n`;
}

/** requirements.yml for collections, each pinned to a version (or the latest). */
export function requirementsYml(collections: { name: string; version?: string | null }[]): string {
  const lines = collections.map(
    (c) => `  - name: ${c.name}${c.version ? `\n    version: "${c.version}"` : ""}`,
  );
  return `---\ncollections:\n${lines.join("\n")}\n`;
}

/** A remote source's collections as the form edits them: a line each, "community.general >=8.0,<10". */
export function collectionsText(collections: RemoteCollection[]): string {
  return collections.map((c) => (c.version ? `${c.name} ${c.version}` : c.name)).join("\n");
}

const NAME = /^[a-z][a-z0-9_]{1,63}(\.[a-z][a-z0-9_]{1,63})?$/;

/** The lines back, with the first line that isn't one (null: all are fine). */
export function parseCollections(text: string): {
  collections: RemoteCollection[];
  bad: string | null;
} {
  const collections: RemoteCollection[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    const [name, ...rest] = line.split(/\s+/);
    const version = rest.join("") || null;
    if (!NAME.test(name) || (version && !/^[0-9A-Za-z.,<>=!*+-]+$/.test(version))) {
      return { collections, bad: line };
    }
    collections.push({ name, version });
  }
  return { collections, bad: null };
}

/** "1.2 MB", "340 KB". */
export function formatSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

/** "1 module", "3 filter plugins": a count of a content type, its name singular for one. */
export function contentCount(type: string, n: number): string {
  const plural = (CONTENT_TYPES[type] ?? type).toLowerCase();
  return `${n} ${n === 1 ? plural.replace(/s$/, "") : plural}`;
}

/** Content types in the order the Contents tab lists them, with their names. */
export const CONTENT_TYPES: Record<string, string> = {
  module: "Modules",
  role: "Roles",
  playbook: "Playbooks",
  lookup: "Lookup plugins",
  filter: "Filter plugins",
  test: "Test plugins",
  inventory: "Inventory plugins",
  callback: "Callback plugins",
  connection: "Connection plugins",
  become: "Become plugins",
  cache: "Cache plugins",
  cliconf: "Cliconf plugins",
  httpapi: "HTTP API plugins",
  netconf: "Netconf plugins",
  shell: "Shell plugins",
  strategy: "Strategy plugins",
  vars: "Vars plugins",
};

/** A namespace's links as the form edits them: a line each, "Repository https://git.example.com/acme". */
export function linksText(links: { name: string; url: string }[]): string {
  return links.map((l) => `${l.name} ${l.url}`).join("\n");
}

/** The lines back: the last word is the URL, the rest its name; bad: the first line that isn't one. */
export function parseLinks(text: string): {
  links: { name: string; url: string }[];
  bad: string | null;
} {
  const links: { name: string; url: string }[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const at = line.lastIndexOf(" ");
    const url = line.slice(at + 1);
    const name = at > 0 ? line.slice(0, at).trim() : "";
    if (!name || name.length > 63 || !/^https?:\/\/\S+$/.test(url)) return { links, bad: line };
    links.push({ name, url });
  }
  return { links, bad: links.length > 10 ? "more than 10 links" : null };
}

/** Galaxy's rule for namespace and collection names. */
export const GALAXY_NAME = /^[a-z][a-z0-9_]{1,63}$/;

/** A worker's Library capacity as it reports it (Topology); locked: set in its environment. */
export interface WorkerLibrary {
  cpus: number;
  jobs: number;
  threads: number;
  locked: ("jobs" | "threads")[];
}

/** The most Library jobs, or versions at once, an admin may give a worker (the API's LIBRARY_MAX). */
export const LIBRARY_MAX = 64;

/** What a worker uses without an admin's choice, as the worker works it out (serve.py library_capacity): a job
 * per 4 CPUs, the CPUs shared among the jobs. */
export function libraryCapacity(
  cpus: number,
  jobs: number | null,
  threads: number | null,
): { jobs: number; threads: number } {
  const j = jobs ?? Math.max(1, Math.floor(cpus / 4));
  return { jobs: j, threads: threads ?? Math.max(1, Math.floor(cpus / j)) };
}
