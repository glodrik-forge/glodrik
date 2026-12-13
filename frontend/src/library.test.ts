// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { CollectionVersion } from "./api";
import {
  ansibleCfg,
  collectionsText,
  compareRoleVersions,
  compareVersions,
  contentPath,
  defaultVersion,
  gitRolesText,
  gitRoleWhere,
  gitVersionsText,
  installCommand,
  jobCapacity,
  largest,
  libraryCapacity,
  libraryUrl,
  parseCollections,
  parseGitRoles,
  remoteSourceState,
  requirementsYml,
  sourceText,
  syncResultText,
  syncsText,
} from "./library";

const v = (version: string, state: CollectionVersion["state"] = "ok") =>
  ({ version, state, source: "upload", published_by: "alice" }) as CollectionVersion;

describe("library", () => {
  it("orders semantic versions", () => {
    const sorted = ["1.10.0", "1.2.0", "1.0.0", "1.0.0-rc.1", "1.0.0-beta.2", "1.0.0-beta.10"].sort(
      compareVersions,
    );
    expect(sorted).toEqual([
      "1.0.0-beta.2",
      "1.0.0-beta.10",
      "1.0.0-rc.1",
      "1.0.0",
      "1.2.0",
      "1.10.0",
    ]);
  });

  it("orders a role's tags as ansible-galaxy does", () => {
    expect(["1.9", "v1.10.3", "2.0", "1.9.0", "v1.2"].sort(compareRoleVersions)).toEqual([
      "v1.2",
      "1.9",
      "1.9.0",
      "v1.10.3",
      "2.0",
    ]);
    expect(defaultVersion([v("1.9"), v("v1.10.0")], "role")?.version).toBe("v1.10.0");
  });

  it("names a role's page and how to install it", () => {
    expect(contentPath("role", "r1")).toBe("/library/roles/r1");
    expect(contentPath("collection", "c1")).toBe("/library/collections/c1");
    expect(installCommand("role", "acme.web", "v1.2")).toBe(
      "ansible-galaxy role install acme.web,v1.2",
    );
    expect(installCommand("collection", "acme.tools", "1.0.0")).toBe(
      "ansible-galaxy collection install acme.tools:1.0.0",
    );
    expect(requirementsYml([{ name: "acme.web", version: "v1.2" }], "role")).toBe(
      '---\nroles:\n  - name: acme.web\n    version: "v1.2"\n',
    );
  });

  it("reads remote sources' roles line by line", () => {
    const { collections, bad } = parseCollections(
      "geerlingguy.docker 7.4.1\nlinux-system-roles",
      "role",
    );
    expect(bad).toBeNull();
    expect(collections).toEqual([
      { name: "geerlingguy.docker", version: "7.4.1" },
      { name: "linux-system-roles", version: null },
    ]);
    expect(parseCollections("acme.web >=1.0", "role").bad).toBe("acme.web >=1.0");
  });

  it("reads a git source's roles with their paths", () => {
    const { roles, bad } = parseGitRoles("acme\nacme.firewall roles/fw/\n# a comment\ninfra extra");
    expect(bad).toBeNull();
    expect(roles).toEqual([
      { name: "acme", version: null, path: null },
      { name: "acme.firewall", version: null, path: "roles/fw" },
      { name: "infra", version: null, path: "extra" },
    ]);
    expect(gitRolesText(roles)).toBe("acme\nacme.firewall roles/fw\ninfra extra");
    for (const bad of ["acme.fw ../x", "acme.fw /abs", "acme.fw a b", "a.b.c"]) {
      expect(parseGitRoles(bad).bad).toBe(bad);
    }
    expect(roles.map(gitRoleWhere)).toEqual([
      "Each role in roles/",
      "roles/fw",
      "Each role in extra/",
    ]);
    expect(gitRoleWhere({ name: "acme.web", version: null })).toBe("roles/web or the top");
    const mode = { git_mode: "tags", git_tag: null, git_branch: null } as const;
    expect(gitVersionsText(mode)).toBe("Tags");
    expect(gitVersionsText({ ...mode, git_tag: "v1.2" })).toBe("Tag v1.2");
    expect(gitVersionsText({ ...mode, git_mode: "branch", git_branch: "main" })).toBe(
      "Commits of main",
    );
  });

  it("shows the highest imported version first", () => {
    expect(defaultVersion([v("1.0.0"), v("2.0.0", "failed"), v("1.5.0")])?.version).toBe("1.5.0");
    expect(defaultVersion([v("0.1.0", "importing")])?.version).toBe("0.1.0");
    expect(defaultVersion([])).toBeUndefined();
  });

  it("builds what to copy", () => {
    const url = libraryUrl("https://glodrik.example.com/", "Acme Corp");
    expect(url).toBe("https://glodrik.example.com/api/library/Acme%20Corp/");
    expect(ansibleCfg(url)).toContain("server_list = glodrik\n");
    expect(requirementsYml([{ name: "acme.tools", version: "1.2.0" }])).toBe(
      '---\ncollections:\n  - name: acme.tools\n    version: "1.2.0"\n',
    );
  });

  it("reads remote sources' collections line by line", () => {
    const text = "community.general >=8.0, <10\n\n# a comment\nacme";
    const { collections, bad } = parseCollections(text);
    expect(bad).toBeNull();
    expect(collections).toEqual([
      { name: "community.general", version: ">=8.0,<10" },
      { name: "acme", version: null },
    ]);
    expect(collectionsText(collections)).toBe("community.general >=8.0,<10\nacme");
    expect(parseCollections("Community.General").bad).toBe("Community.General");
  });

  it("says where a version came from", () => {
    expect(sourceText(v("1.0.0"))).toBe("Uploaded by alice");
    expect(sourceText({ ...v("1.0.0"), source: "sync", remote_source_name: "Galaxy" })).toBe(
      "Synced from Galaxy",
    );
  });
});

describe("namespace links", () => {
  it("reads a line per link", async () => {
    const { linksText, parseLinks } = await import("./library");
    const { links, bad } = parseLinks(
      "Issue tracker https://git.example.com/issues\n\nDocs https://docs.example.com",
    );
    expect(bad).toBeNull();
    expect(links).toEqual([
      { name: "Issue tracker", url: "https://git.example.com/issues" },
      { name: "Docs", url: "https://docs.example.com" },
    ]);
    expect(linksText(links)).toBe(
      "Issue tracker https://git.example.com/issues\nDocs https://docs.example.com",
    );
    expect(parseLinks("https://x.example.com").bad).toBe("https://x.example.com");
  });
});

describe("libraryCapacity", () => {
  it("works it out from the CPUs and the RAM as the worker does", () => {
    expect(libraryCapacity(1, 64000, null, null)).toEqual({ jobs: 1, threads: 1 });
    expect(libraryCapacity(8, 64000, null, null)).toEqual({ jobs: 2, threads: 4 });
    expect(libraryCapacity(16, 64000, null, null)).toEqual({ jobs: 4, threads: 4 });
    expect(libraryCapacity(8, 64000, 1, null)).toEqual({ jobs: 1, threads: 8 });
    expect(libraryCapacity(8, 64000, 3, 2)).toEqual({ jobs: 3, threads: 2 });
    expect(libraryCapacity(8, 3700, null, null)).toEqual({ jobs: 2, threads: 1 });
  });
});

describe("jobCapacity", () => {
  it("works it out from the CPUs and the RAM as the worker does", () => {
    expect(jobCapacity(1, 64000)).toBe(1);
    expect(jobCapacity(4, 3700)).toBe(2);
    expect(jobCapacity(8, 3700)).toBe(2);
    expect(jobCapacity(32, 64000)).toBe(16);
    expect(jobCapacity(8, 1000)).toBe(1);
  });
});

describe("syncResultText", () => {
  it("names only what happened", () => {
    expect(syncResultText({ imported: 0, failed: 0, refused: 0, collections: [] })).toBe("0 new");
    expect(
      syncResultText({ imported: 2, failed: 1, refused: 0, removed: 12, collections: [] }),
    ).toBe("2 new, 1 failed, 12 removed");
  });
});

describe("remoteSourceState", () => {
  const at = "2026-12-01T10:00:00Z";
  it("is the state of the last sync, and a canceled one leaves the state before it", () => {
    expect(remoteSourceState({ sync_status: null, synced_at: null })).toBe("never");
    expect(remoteSourceState({ sync_status: "pending", synced_at: at })).toBe("syncing");
    expect(remoteSourceState({ sync_status: "running", synced_at: null })).toBe("syncing");
    expect(remoteSourceState({ sync_status: "successful", synced_at: at })).toBe("synced");
    expect(remoteSourceState({ sync_status: "error", synced_at: at })).toBe("failed");
    expect(remoteSourceState({ sync_status: "canceled", synced_at: at })).toBe("synced");
    expect(remoteSourceState({ sync_status: "canceled", synced_at: null })).toBe("never");
  });
});

describe("syncsText", () => {
  const entries = (n: number) => Array.from({ length: n }, (_, i) => ({ name: `acme.c${i}` }));
  it("counts what a remote source syncs", () => {
    expect(syncsText({ collections: entries(3), roles: entries(1) } as never)).toBe(
      "3 collections, 1 role",
    );
    expect(syncsText({ collections: entries(1), roles: [] } as never)).toBe("1 collection");
    expect(syncsText({ collections: [], roles: entries(2) } as never)).toBe("2 roles");
    expect(syncsText({ collections: [], roles: [] })).toBe("Nothing yet");
  });
});

describe("largest", () => {
  it("keeps the n largest, largest first, ties by name, none of size 0", () => {
    const rows = [
      { name: "b", n: 2 },
      { name: "a", n: 2 },
      { name: "c", n: 5 },
      { name: "d", n: 0 },
      { name: "e", n: 1 },
    ];
    expect(largest(rows, (x) => x.n, 3).map((x) => x.name)).toEqual(["c", "a", "b"]);
    expect(largest(rows, (x) => x.n).map((x) => x.name)).toEqual(["c", "a", "b", "e"]);
  });
});
