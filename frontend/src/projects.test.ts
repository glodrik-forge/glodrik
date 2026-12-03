// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { Project, ProjectContent } from "./api";
import { formatAgo } from "./components/format";
import {
  branchLabel,
  directoryOf,
  fileUrl,
  jobsTabLink,
  playbooksByDirectory,
  playTitle,
  projectContentLink,
  projectContentRows,
  projectState,
  repoPath,
  topDirectoryOf,
  webUrl,
} from "./projects";

describe("repoPath", () => {
  it("reads https, scp-like and ssh URLs", () => {
    expect(repoPath("https://github.com/acme/infra.git")).toBe("acme/infra");
    expect(repoPath("git@github.com:acme/infra.git")).toBe("acme/infra");
    expect(repoPath("ssh://git@git.example.com:2222/group/sub/infra.git")).toBe("group/sub/infra");
    expect(repoPath("https://git.example.com/acme/infra/")).toBe("acme/infra");
    expect(repoPath("file:///srv/git/demo")).toBe("srv/git/demo");
  });
  it("keeps what it can't read", () => {
    expect(repoPath("not a url")).toBe("not a url");
    expect(repoPath(null)).toBe("");
  });
});

describe("projectState", () => {
  const p = (over: Partial<Project>) =>
    ({ kind: "git", sync_status: null, revision: null, ...over }) as Project;
  it("follows the last sync", () => {
    expect(projectState(p({ kind: "local" }))).toBe("local");
    expect(projectState(p({}))).toBe("never");
    expect(projectState(p({ sync_status: "running" }))).toBe("syncing");
    expect(projectState(p({ sync_status: "waiting" }))).toBe("syncing");
    expect(projectState(p({ sync_status: "error", revision: "abc" }))).toBe("failed");
    expect(projectState(p({ sync_status: "successful", revision: "abc" }))).toBe("synced");
    expect(projectState(p({ sync_status: "canceled", revision: "abc" }))).toBe("synced");
    expect(projectState(p({ sync_status: "canceled" }))).toBe("never");
  });
});

describe("formatAgo", () => {
  const now = Date.parse("2026-11-08T12:00:00Z");
  it("counts back", () => {
    expect(formatAgo("2026-11-08T11:59:30Z", now)).toBe("just now");
    expect(formatAgo("2026-11-08T11:55:00Z", now)).toBe("5 min ago");
    expect(formatAgo("2026-11-08T09:00:00Z", now)).toBe("3 h ago");
    expect(formatAgo("2026-11-07T09:00:00Z", now)).toBe("yesterday");
    expect(formatAgo("2026-11-01T12:00:00Z", now)).toBe("7 days ago");
    expect(formatAgo(null, now)).toBe("");
  });
});

describe("branchLabel", () => {
  const p = (over: Partial<Project>) =>
    ({ kind: "git", branch: null, synced_branch: null, ...over }) as Project;
  it("names the branch", () => {
    expect(branchLabel(p({ branch: "release" }))).toBe("release");
    expect(branchLabel(p({ synced_branch: "main" }))).toBe("main");
    expect(branchLabel(p({}))).toBe("default branch");
    expect(branchLabel(p({ kind: "local" }))).toBe("");
  });
});

describe("webUrl and fileUrl", () => {
  it("derive the web address", () => {
    expect(webUrl("git@git.example.org:automation/linux-baseline.git")).toBe(
      "https://git.example.org/automation/linux-baseline",
    );
    expect(webUrl("ssh://git@git.example.org:2222/automation/base.git")).toBe(
      "https://git.example.org/automation/base",
    );
    expect(webUrl("https://user:token@github.com/acme/infra.git")).toBe(
      "https://github.com/acme/infra",
    );
    expect(webUrl("file:///srv/git/demo")).toBeNull();
    expect(webUrl(null)).toBeNull();
  });
  it("link a file at a commit", () => {
    expect(fileUrl("https://github.com/acme/infra.git", "abc", "playbooks/site.yml")).toBe(
      "https://github.com/acme/infra/blob/abc/playbooks/site.yml",
    );
    expect(fileUrl("git@codeberg.org:acme/infra.git", "abc", "a b.yml")).toBe(
      "https://codeberg.org/acme/infra/src/commit/abc/a%20b.yml",
    );
    expect(fileUrl("https://github.com/acme/infra.git", null, "site.yml")).toBeNull();
  });
});

it("links activity to the matching project, type, period and status", () => {
  const span = { start: 1000, end: 2000 };
  expect(jobsTabLink("/projects/id", "sync", span, "failed")).toBe(
    "/projects/id?tab=jobs&template=sync&from=1000&to=2000&status=failed",
  );
  expect(jobsTabLink("/inventories/id", "playbook", span)).toBe(
    "/inventories/id?tab=jobs&template=playbook&from=1000&to=2000",
  );
});

it("finds synced content by path or description and keeps the commit-relative path", () => {
  const content: ProjectContent = {
    branch: "main",
    revision: "abc",
    content_revision: null,
    synced_at: "",
    job_id: "",
    playbooks: [
      { path: "network/site.yml", name: "Setup routers" },
      { path: "linux/site.yml", name: null },
    ],
    roles: [
      {
        source: "requirements",
        path: "requirements.yml",
        name: "common",
        version: "1.0",
        description: null,
      },
    ],
    collections: [],
  };
  expect(projectContentRows(content, "playbooks", "ROUTERS")).toMatchObject([
    { name: "site.yml", path: "network/site.yml" },
  ]);
  expect(projectContentRows(content, "playbooks", " linux ")).toMatchObject([
    { path: "linux/site.yml" },
  ]);
  expect(projectContentRows(content, "roles", "requirements")).toMatchObject([
    { name: "common", source: "requirements" },
  ]);
  expect(projectContentRows(content, "collections", "")).toEqual([]);
});

it("names a play by its name, its import or its place", () => {
  expect(playTitle({ name: "Web servers", hosts: "web" }, 0)).toBe("Web servers");
  expect(playTitle({ import_playbook: "db.yml" }, 1)).toBe("Imports db.yml");
  expect(playTitle({ "ansible.builtin.import_playbook": "db.yml" }, 1)).toBe("Imports db.yml");
  expect(playTitle({ name: " ", hosts: "all" }, 2)).toBe("Play 3");
});

it("links a content count to its category on the Content tab", () => {
  expect(projectContentLink("playbooks")).toBe("?tab=content");
  expect(projectContentLink("roles")).toBe("?tab=content&content=roles");
});

it("groups playbooks by top-level directory, the rest in one bucket, and filters by it", () => {
  expect([
    directoryOf("a/b/site.yml"),
    topDirectoryOf("a/b/site.yml"),
    directoryOf("site.yml"),
  ]).toEqual(["a/b", "a", ""]);
  const pbs = [
    "a/1.yml",
    "a/x/2.yml",
    "a/3.yml",
    "b/1.yml",
    "b/2.yml",
    "c/1.yml",
    "d/1.yml",
    "top.yml",
  ].map((path) => ({ path, name: null }));
  expect(playbooksByDirectory(pbs, 6)).toEqual([
    { dir: "a", count: 3 },
    { dir: "b", count: 2 },
    { dir: "", count: 1 },
    { dir: "c", count: 1 },
    { dir: "d", count: 1 },
  ]);
  expect(playbooksByDirectory(pbs, 3)).toEqual([
    { dir: "a", count: 3 },
    { dir: "b", count: 2 },
    { dir: null, count: 3 },
  ]);
  const content = {
    branch: null,
    revision: "r",
    content_revision: null,
    synced_at: "",
    job_id: "",
    playbooks: pbs,
    roles: [],
    collections: [],
  };
  expect(
    projectContentRows(content, "playbooks", "", ["a", ""]).map((r) => [r.path, r.directory]),
  ).toEqual([
    ["a/1.yml", "a"],
    ["a/x/2.yml", "a/x"],
    ["a/3.yml", "a"],
    ["top.yml", ""],
  ]);
});
