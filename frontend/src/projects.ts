import { FINISHED, type Project } from "./api";

/** A project's state on the projects list: from its last sync, or local. */
export type ProjectState = "synced" | "syncing" | "failed" | "never" | "local";

export const STATE_LABELS: Record<ProjectState, string> = {
  synced: "Synced", syncing: "Syncing", failed: "Failed", never: "Never synced", local: "Local",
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
export const branchLabel = (p: Project) => (p.kind !== "git" ? "" : p.branch ?? p.synced_branch ?? "default branch");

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
  if (u.protocol === "https:" || u.protocol === "http:") return `${u.protocol}//${u.host}/${clean(u.pathname)}`;
  if (u.protocol === "ssh:" || u.protocol === "git:") return `https://${u.hostname}/${clean(u.pathname)}`;
  return null;
}

/** A file at a commit on the repository's web page: Gitea and Forgejo use /src/commit/, GitHub, GitLab
 * and most others /blob/. */
export function fileUrl(url: string | null, revision: string | null, path: string): string | null {
  const base = webUrl(url);
  if (!base || !revision) return null;
  const file = path.split("/").map(encodeURIComponent).join("/");
  return /gitea|forgejo|codeberg/i.test(new URL(base).hostname)
    ? `${base}/src/commit/${revision}/${file}` : `${base}/blob/${revision}/${file}`;
}
