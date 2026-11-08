import { FINISHED, type Project } from "./api";

/** A project's state on the projects list: from its last sync, or local. */
export type ProjectState = "synced" | "syncing" | "failed" | "never" | "local";

export const STATE_LABELS: Record<ProjectState, string> = {
  synced: "Synced", syncing: "Syncing", failed: "Failed", never: "Not synced", local: "Local",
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
