import { describe, expect, it } from "vitest";
import type { Project } from "./api";
import { formatAgo } from "./components/format";
import { branchLabel, fileUrl, projectState, repoPath, webUrl } from "./projects";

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
  const p = (over: Partial<Project>) => ({ kind: "git", sync_status: null, revision: null, ...over }) as Project;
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
  const p = (over: Partial<Project>) => ({ kind: "git", branch: null, synced_branch: null, ...over }) as Project;
  it("names the branch", () => {
    expect(branchLabel(p({ branch: "release" }))).toBe("release");
    expect(branchLabel(p({ synced_branch: "main" }))).toBe("main");
    expect(branchLabel(p({}))).toBe("default branch");
    expect(branchLabel(p({ kind: "local" }))).toBe("");
  });
});

describe("webUrl and fileUrl", () => {
  it("derive the web address", () => {
    expect(webUrl("git@git.example.org:automation/linux-baseline.git")).toBe("https://git.example.org/automation/linux-baseline");
    expect(webUrl("ssh://git@git.example.org:2222/automation/base.git")).toBe("https://git.example.org/automation/base");
    expect(webUrl("https://user:token@github.com/acme/infra.git")).toBe("https://github.com/acme/infra");
    expect(webUrl("file:///srv/git/demo")).toBeNull();
    expect(webUrl(null)).toBeNull();
  });
  it("link a file at a commit", () => {
    expect(fileUrl("https://github.com/acme/infra.git", "abc", "playbooks/site.yml"))
      .toBe("https://github.com/acme/infra/blob/abc/playbooks/site.yml");
    expect(fileUrl("git@codeberg.org:acme/infra.git", "abc", "a b.yml"))
      .toBe("https://codeberg.org/acme/infra/src/commit/abc/a%20b.yml");
    expect(fileUrl("https://github.com/acme/infra.git", null, "site.yml")).toBeNull();
  });
});
