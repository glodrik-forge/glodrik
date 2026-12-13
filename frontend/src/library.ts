// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The Library's logic for its pages (docs: design/library.md): versions in order, labels, what to copy to install,
 * and the remote sources' collections and roles as lines. */
import {
  type Collection,
  type CollectionVersion,
  FINISHED,
  type LibrarySyncResult,
  type RemoteCollection,
  type RemoteRole,
  type RemoteSource,
  type VersionSource,
  type VersionState,
} from "./api";
import type { ProjectState } from "./projects";

type Kind = Collection["kind"];

/** A collection's or role's page, and their list. */
export const contentList = (kind: Kind) =>
  kind === "role" ? "/library/roles" : "/library/collections";
export const contentPath = (kind: Kind, id: string) => `${contentList(kind)}/${id}`;

/** "collection" or "role", for texts. */
export const kindNoun = (kind: Kind) => (kind === "role" ? "role" : "collection");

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

/** Sorts a role's versions (its tags) about as ansible-galaxy does, as the API's loose_key: a leading v ignored,
 * numbers by value (2.0 > v1.10.3 > 1.9), letters before numbers. */
export function compareRoleVersions(a: string, b: string): number {
  const parts = (v: string) => v.replace(/^[vV]/, "").match(/\d+|[A-Za-z]+/g) ?? [];
  const p = parts(a);
  const q = parts(b);
  for (let i = 0; i < Math.max(p.length, q.length); i++) {
    if (p[i] === undefined) return -1;
    if (q[i] === undefined) return 1;
    const n = /^\d/.test(p[i]);
    const m = /^\d/.test(q[i]);
    if (n !== m) return n ? 1 : -1;
    if (n && Number(p[i]) !== Number(q[i])) return Number(p[i]) - Number(q[i]);
    if (!n && p[i].toLowerCase() !== q[i].toLowerCase())
      return p[i].toLowerCase() < q[i].toLowerCase() ? -1 : 1;
  }
  return 0;
}

/** Sorts versions of a kind: a collection's semantic versions, a role's tags. */
export const versionOrder = (kind: Kind) =>
  kind === "role" ? compareRoleVersions : compareVersions;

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

/** The version a collection's or role's page shows first: the highest imported, else the newest. */
export function defaultVersion(
  versions: CollectionVersion[],
  kind: Kind = "collection",
): CollectionVersion | undefined {
  const order = versionOrder(kind);
  const sorted = [...versions].sort((a, b) => order(b.version, a.version));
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

/** requirements.yml for collections (or roles), each pinned to a version (or the latest). */
export function requirementsYml(
  collections: { name: string; version?: string | null }[],
  kind: Kind = "collection",
): string {
  const lines = collections.map(
    (c) => `  - name: ${c.name}${c.version ? `\n    version: "${c.version}"` : ""}`,
  );
  return `---\n${kind === "role" ? "roles" : "collections"}:\n${lines.join("\n")}\n`;
}

/** The command that installs a version: ansible-galaxy collection install ns.name:1.0.0, role install ns.name,1.0. */
export function installCommand(kind: Kind, name: string, version: string): string {
  return kind === "role"
    ? `ansible-galaxy role install ${name},${version}`
    : `ansible-galaxy collection install ${name}:${version}`;
}

/** A remote source's collections as the form edits them: a line each, "community.general >=8.0,<10". */
export function collectionsText(collections: RemoteCollection[]): string {
  return collections.map((c) => (c.version ? `${c.name} ${c.version}` : c.name)).join("\n");
}

const NAME = /^[a-z][a-z0-9_]{1,63}(\.[a-z][a-z0-9_]{1,63})?$/;
/** A role's (Galaxy's roles also have capitals and hyphens) and its version, a tag. */
const ROLE_NAME = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}(\.[A-Za-z0-9][A-Za-z0-9_-]{0,63})?$/;
const ROLE_VERSION = /^[A-Za-z0-9][A-Za-z0-9._+-]{0,127}$/;

/** The lines back, with the first line that isn't one (null: all are fine). Roles: a name and one version. */
export function parseCollections(
  text: string,
  kind: Kind = "collection",
): {
  collections: RemoteCollection[];
  bad: string | null;
} {
  const collections: RemoteCollection[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    const [name, ...rest] = line.split(/\s+/);
    const version = rest.join("") || null;
    const ok =
      kind === "role"
        ? ROLE_NAME.test(name) && (!version || ROLE_VERSION.test(version))
        : NAME.test(name) && (!version || /^[0-9A-Za-z.,<>=!*+-]+$/.test(version));
    if (!ok) return { collections, bad: line };
    collections.push({ name, version });
  }
  return { collections, bad: null };
}

/** A git source's roles as its form shows them: one per line, a role or a namespace and an optional path. */
export function gitRolesText(roles: RemoteRole[]): string {
  return roles.map((r) => (r.path ? `${r.name} ${r.path}` : r.name)).join("\n");
}

/** A directory in the repository, as the API takes it: relative, without . or .. parts. */
const GIT_PATH = /^(?!.*(^|\/)\.\.?(\/|$))[A-Za-z0-9._-]+(\/[A-Za-z0-9._-]+)*$/;

/** A git source's role lines back, with the first line that isn't one (null: all are fine). */
export function parseGitRoles(text: string): { roles: RemoteRole[]; bad: string | null } {
  const roles: RemoteRole[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    const [name, path = "", ...rest] = line.split(/\s+/);
    const clean = path.replace(/\/+$/, "");
    if (!ROLE_NAME.test(name) || rest.length || (path && !GIT_PATH.test(clean))) {
      return { roles, bad: line };
    }
    roles.push({ name, version: null, path: clean || null });
  }
  return { roles, bad: null };
}

/** Where a git source finds a role or a namespace's roles. */
export function gitRoleWhere(r: RemoteRole): string {
  if (r.path) return r.name.includes(".") ? r.path : `Each role in ${r.path}/`;
  return r.name.includes(".") ? `roles/${r.name.split(".")[1]} or the top` : "Each role in roles/";
}

/** A git source's versions: its tags, one tag, or a branch's commits. */
export function gitVersionsText(
  r: Pick<RemoteSource, "git_mode" | "git_tag" | "git_branch">,
): string {
  if (r.git_mode === "branch") {
    return `Commits of ${r.git_branch ?? "the project's or the default branch"}`;
  }
  return r.git_tag ? `Tag ${r.git_tag}` : "Tags";
}

/** A remote source's types, as its form and the list name them. */
export const REMOTE_KINDS = { galaxy: "Galaxy server", git: "Git repository" } as const;

/** Where a remote source syncs from: its URL, or for a git source on a project, that. */
export const remoteWhere = (r: { url: string; project_id: string | null }) =>
  r.url || (r.project_id ? "A project's repository" : "");

/** "1.2 MB", "340 KB". */
/** A sync's outcome: "3 new, 1 failed, 12 removed". */
/** The n largest by size, largest first, for a chart of them: those of size 0 left out, equal ones by name. */
export function largest<T extends { name: string }>(rows: T[], size: (x: T) => number, n = 8): T[] {
  return rows
    .filter((x) => size(x) > 0)
    .sort((a, b) => size(b) - size(a) || a.name.localeCompare(b.name))
    .slice(0, n);
}

/** What a remote source syncs, as counts of its entries: "3 collections, 1 role" (a namespace is one entry). */
export function syncsText(r: Pick<RemoteSource, "collections" | "roles">): string {
  const parts = [
    [r.collections.length, "collection"],
    [r.roles.length, "role"],
  ] as const;
  const text = parts
    .filter(([n]) => n > 0)
    .map(([n, word]) => `${n} ${word}${n === 1 ? "" : "s"}`)
    .join(", ");
  return text || "Nothing yet";
}

/** A remote source's state, as a project's: a canceled sync leaves the versions before it, so the state before it. */
export function remoteSourceState(
  r: Pick<RemoteSource, "sync_status" | "synced_at">,
): ProjectState {
  const s = r.sync_status;
  if (s && !FINISHED.includes(s)) return "syncing";
  if (s === "failed" || s === "error") return "failed";
  return r.synced_at ? "synced" : "never";
}

export function syncResultText(r: LibrarySyncResult): string {
  return [
    `${r.imported} new`,
    r.failed ? `${r.failed} failed` : "",
    r.refused ? `${r.refused} refused` : "",
    r.removed ? `${r.removed} removed` : "",
  ]
    .filter(Boolean)
    .join(", ");
}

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

/** How many playbook jobs and syncs a worker runs at a time, as it reports it; locked: set in its environment. */
export interface WorkerCapacity {
  cpus: number;
  memory_mb: number;
  jobs: number;
  locked: boolean;
}

/** The most jobs at a time an admin may give a worker (the API's PARALLEL_MAX). */
export const PARALLEL_MAX = 256;

/** Half of a worker's RAM beside the services, in MB: one for its jobs, one for the Library's (serve.py _share). */
const share = (memory: number) => Math.floor(Math.max(0, memory - 1536) / 2);

/** The jobs at a time a worker runs without an admin's choice (serve.py job_capacity): one per 2 CPUs, as many as
 * its RAM takes. */
export function jobCapacity(cpus: number, memory: number): number {
  return Math.max(1, Math.min(Math.floor(cpus / 2), Math.floor(share(memory) / 512)));
}

/** A worker's Library capacity as it reports it (Topology); locked: set in its environment. */
export interface WorkerLibrary {
  cpus: number;
  memory_mb: number | null;
  jobs: number;
  threads: number;
  locked: ("jobs" | "threads")[];
}

/** The most Library jobs, or versions at once, an admin may give a worker (the API's LIBRARY_MAX). */
export const LIBRARY_MAX = 64;

/** What a worker uses without an admin's choice, as the worker works it out (serve.py library_capacity): a job
 * per 4 CPUs, the CPUs shared among the jobs, as many as its RAM takes. */
export function libraryCapacity(
  cpus: number,
  memory: number,
  jobs: number | null,
  threads: number | null,
): { jobs: number; threads: number } {
  const ram = share(memory);
  const j = jobs ?? Math.max(1, Math.min(Math.floor(cpus / 4), Math.floor(ram / 406)));
  const imports = Math.floor((Math.floor(ram / j) - 256) / 150);
  return { jobs: j, threads: threads ?? Math.max(1, Math.min(Math.floor(cpus / j), imports)) };
}
