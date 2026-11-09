import { describe, expect, it } from "vitest";
import type { AuditEntry } from "./api";
import { actionLabel, changeSummary, objectLink } from "./pages/AuditLog";

const entry = (over: Partial<AuditEntry>): AuditEntry => ({
  id: 1, time: "2026-11-09T08:00:00Z", actor_type: "user", actor_id: null, actor_name: "admin", source: null,
  forwarded_for: null, user_agent: null, request_id: null, action: "project.updated", object_type: "project",
  object_id: "p1", object_name: "web", parent_type: null, parent_id: null, organization_id: null, team_id: null,
  changes: {}, ...over,
});

describe("audit log labels", () => {
  it("names actions in words", () => {
    expect(actionLabel("project.updated")).toBe("Changed");
    expect(actionLabel("session.failed")).toBe("Sign-in failed");
    expect(actionLabel("user_group.member_added")).toBe("Member added");
    expect(actionLabel("something.new_thing")).toBe("new thing");
  });

  it("sums up what changed", () => {
    expect(changeSummary(entry({ changes: { description: { old: "", new: "x" }, branch: { old: null, new: "main" } } })))
      .toBe("description, branch");
    expect(changeSummary(entry({ action: "project.created", changes: { name: "web", path: "/x" } }))).toBe("2 fields");
    expect(changeSummary(entry({ action: "session.failed", changes: { reason: "wrong username or password" } })))
      .toBe("Wrong username or password");
    expect(changeSummary(entry({ action: "project.synced", changes: { job: 12, trigger: "webhook" } }))).toBe("#12 · webhook");
  });

  it("links to objects that still have a page", () => {
    expect(objectLink(entry({}))).toBe("/projects/p1");
    expect(objectLink(entry({ action: "project.deleted" }))).toBeNull();
    expect(objectLink(entry({ object_type: "host", object_id: "h1", parent_type: "inventory", parent_id: "i1" })))
      .toBe("/inventories/i1/hosts/h1");
    expect(objectLink(entry({ object_type: "credential" }))).toBeNull();
  });
});
