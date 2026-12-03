// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { type ContentItem, FINISHED, type Project, type ProjectContent } from "./api";

/** A project's state on the projects list: from its last sync, or local. */
export type ProjectState = "synced" | "syncing" | "failed" | "never" | "local";

export const STATE_LABELS: Record<ProjectState, string> = {
  synced: "Synced",
  syncing: "Syncing",
  failed: "Failed",
  never: "Never synced",
  local: "Local",
};

export function projectState(p: Project): ProjectState {
  if (p.kind !== "git") return "local";
  const s = p.sync_status;
  if (s && !FINISHED.includes(s)) return "syncing";
  if (s === "failed" || s === "error") return "failed";
  // A canceled sync leaves the commit before it in use.
  return p.revision ? "synced" : "never";
}

/** The repository's path on its server, from a git URL: "acme/infra" for
 * https://git.example.com/acme/infra.git, git@git.example.com:acme/infra.git or
 * ssh://git@git.example.com:2222/acme/infra.git. The URL itself if it can't be read. */
export function repoPath(url: string | null): string {
  if (!url) return "";
  let path: string;
  const scp = /^[^/@:]+@[^/:]+:(?!\/\/)(.+)$/.exec(url); // user@host:path
  if (scp) {
    path = scp[1];
  } else {
    try {
      path = new URL(url).pathname;
    } catch {
      return url;
    }
  }
  path = path.replace(/^\/+|\/+$/g, "").replace(/\.git$/, "");
  return path || url;
}

/** The branch a project syncs, as shown: its own, else the repository's default branch as the last sync
 * found it, else (never synced) "default branch". */
export const branchLabel = (p: Project) =>
  p.kind !== "git" ? "" : (p.branch ?? p.synced_branch ?? "default branch");

/** A project's or an inventory's Jobs tab (page: its path) narrowed to its syncs or its playbook jobs of a period,
 * and a status: where a Details chart's day or Open list goes (DetailsActivity). */
export function jobsTabLink(
  page: string,
  template: "sync" | "playbook",
  span: { start: number; end: number },
  status?: string | null,
) {
  const q = new URLSearchParams({
    tab: "jobs",
    template,
    from: String(span.start),
    to: String(span.end),
  });
  if (status) q.set("status", status);
  return `${page}?${q}`;
}

/** The repository's web address, derived from its git URL: https URLs without ".git" and credentials,
 * SSH URLs (user@host:path, ssh://) as https on the same host. null for what can't be derived. */
export function webUrl(url: string | null): string | null {
  if (!url) return null;
  const clean = (path: string) => path.replace(/^\/+|\/+$/g, "").replace(/\.git$/, "");
  const scp = /^[^/@:]+@([^/:]+):(?!\/\/)(.+)$/.exec(url);
  if (scp) return clean(scp[2]) ? `https://${scp[1]}/${clean(scp[2])}` : null;
  let u: URL;
  try {
    u = new URL(url);
  } catch {
    return null;
  }
  if (!clean(u.pathname)) return null;
  if (u.protocol === "https:" || u.protocol === "http:")
    return `${u.protocol}//${u.host}/${clean(u.pathname)}`;
  if (u.protocol === "ssh:" || u.protocol === "git:")
    return `https://${u.hostname}/${clean(u.pathname)}`;
  return null;
}

/** A file at a commit on the repository's web page: Gitea and Forgejo use /src/commit/, GitHub, GitLab
 * and most others /blob/. */
export function fileUrl(url: string | null, revision: string | null, path: string): string | null {
  const base = webUrl(url);
  if (!base || !revision) return null;
  const file = path.split("/").map(encodeURIComponent).join("/");
  return /gitea|forgejo|codeberg/i.test(new URL(base).hostname)
    ? `${base}/src/commit/${revision}/${file}`
    : `${base}/blob/${revision}/${file}`;
}

export const CONTENT_TABS = [
  { key: "playbooks", label: "Playbooks", noun: "playbook" },
  { key: "roles", label: "Roles", noun: "role" },
  { key: "collections", label: "Collections", noun: "collection" },
] as const;
export type ContentTab = (typeof CONTENT_TABS)[number]["key"];

/** The project page's Content tab at a category (playbooks: the tab's own default). */
export const projectContentLink = (tab: ContentTab) =>
  tab === "playbooks" ? "?tab=content" : `?tab=content&content=${tab}`;

type ContentRow = {
  key: string;
  name: string;
  path: string;
  description: string | null;
  source: ContentItem["source"] | null;
  version: string | null;
  /** The directory it's in, "" at the repository's top; null for what the requirements installed. */
  directory: string | null;
  /** A role's or collection's metadata (ContentItem.meta). */
  item?: ContentItem;
};

/** A path's directory and its top-level directory; "" at the repository's top. */
export const directoryOf = (path: string) =>
  path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "";
export const topDirectoryOf = (path: string) =>
  path.includes("/") ? path.slice(0, path.indexOf("/")) : "";
/** How a directory reads: "" is the repository's top. */
export const directoryLabel = (dir: string) => dir || "(top level)";

/** Playbooks per top-level directory, most first (then by name); past `max` directories the rest in one bucket
 * (dir null, "Other directories"). */
export function playbooksByDirectory(
  playbooks: { path: string }[],
  max = 6,
): { dir: string | null; count: number }[] {
  const counts = new Map<string, number>();
  for (const pb of playbooks)
    counts.set(topDirectoryOf(pb.path), (counts.get(topDirectoryOf(pb.path)) ?? 0) + 1);
  const sorted = [...counts]
    .sort(([a, x], [b, y]) => y - x || a.localeCompare(b))
    .map(([dir, count]) => ({ dir, count }));
  if (sorted.length <= max) return sorted;
  const rest = sorted.slice(max - 1).reduce((n, d) => n + d.count, 0);
  return [...sorted.slice(0, max - 1), { dir: null, count: rest }];
}

/** A tab's rows matching the search (and, for playbooks, the chosen top-level directories). */
export function projectContentRows(
  content: ProjectContent | null | undefined,
  tab: ContentTab,
  search: string,
  dirs: string[] = [],
): ContentRow[] {
  const q = search.trim().toLowerCase();
  const matches = (...fields: (string | null)[]) =>
    fields.some((field) => field?.toLowerCase().includes(q));
  if (!content) return [];
  if (tab === "playbooks") {
    return content.playbooks
      .filter(
        (item) =>
          matches(item.path, item.name) &&
          (!dirs.length || dirs.includes(topDirectoryOf(item.path))),
      )
      .map((item) => ({
        key: item.path,
        name: item.path.split("/").pop() ?? item.path,
        path: item.path,
        description: item.name,
        source: null,
        version: null,
        directory: directoryOf(item.path),
      }));
  }
  return content[tab]
    .filter((item) => matches(item.name, item.description, item.path))
    .map((item) => ({
      key: `${item.source}:${item.path}`,
      name: item.name,
      path: item.path,
      description: item.description,
      source: item.source,
      version: item.version,
      directory: item.source === "repository" ? directoryOf(item.path) : null,
      item,
    }));
}

/** A play's heading: its name, what it imports, or its place in the playbook. */
export function playTitle(play: Record<string, unknown>, index: number): string {
  const imported = play.import_playbook ?? play["ansible.builtin.import_playbook"];
  if (typeof play.name === "string" && play.name.trim()) return play.name;
  if (typeof imported === "string") return `Imports ${imported}`;
  return `Play ${index + 1}`;
}
