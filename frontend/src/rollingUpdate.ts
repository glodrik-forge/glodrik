// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A rolling update as the topology shows it: the hosts by release, and those that hold the newest release's
// features back (versions.py: the level is the oldest release among them).

/** An API host or a worker, with the version it runs (the topology's hosts). */
export interface VersionHost {
  kind: "api" | "worker";
  name: string;
  version: string;
  online: boolean;
  seen_at: string;
}

export interface RollingUpdate {
  /** Each release with its hosts' names, newest first. */
  releases: { release: string; names: string[] }[];
  newest: string;
  /** Hosts on an older release than the newest, by name. */
  behind: string[];
  /** API hosts behind that are offline: gone for good, they can be forgotten. */
  forgettable: VersionHost[];
}

const releaseOf = (version: string) => /^\d+\.\d+\.\d+/.exec(version)?.[0] ?? version;

const order = (release: string) => release.split(".").map(Number);

function newer(a: string, b: string): number {
  const [x, y] = [order(a), order(b)];
  for (let i = 0; i < 3; i++) if (x[i] !== y[i]) return (y[i] ?? 0) - (x[i] ?? 0);
  return 0;
}

/** The update under way, or null when every host runs the same release. */
export function rollingUpdate(hosts: VersionHost[]): RollingUpdate | null {
  const byRelease = new Map<string, Set<string>>();
  for (const h of hosts) {
    const release = releaseOf(h.version);
    byRelease.set(release, (byRelease.get(release) ?? new Set()).add(h.name));
  }
  if (byRelease.size < 2) return null;
  const releases = [...byRelease.entries()]
    .sort(([a], [b]) => newer(a, b))
    .map(([release, names]) => ({ release, names: [...names].sort() }));
  const newest = releases[0].release;
  const behind = [...new Set(releases.slice(1).flatMap((r) => r.names))].sort();
  const forgettable = hosts.filter(
    (h) => h.kind === "api" && !h.online && releaseOf(h.version) !== newest,
  );
  return { releases, newest, behind, forgettable };
}

/** "a", "a and b", "a, b and c". */
export function names(list: string[]): string {
  return list.length < 2 ? (list[0] ?? "") : `${list.slice(0, -1).join(", ")} and ${list.at(-1)}`;
}
