// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { AuditEntry } from "./api";
import {
  actionLabel,
  auditCategory,
  changeSummary,
  eventChange,
  eventResource,
  eventSource,
  eventSubline,
  eventTitle,
  historySentence,
  objectLink,
} from "./audit";

const entry = (over: Partial<AuditEntry>): AuditEntry => ({
  id: 1,
  time: "2026-11-09T08:00:00Z",
  actor_type: "user",
  actor_id: null,
  actor_name: "admin",
  source: null,
  forwarded_for: null,
  user_agent: null,
  request_id: null,
  action: "project.updated",
  object_type: "project",
  object_id: "p1",
  object_name: "web",
  parent_type: null,
  parent_id: null,
  organization_id: null,
  team_id: null,
  changes: {},
  ...over,
});

describe("audit log labels", () => {
  it("names actions in words", () => {
    expect(actionLabel("project.updated")).toBe("Changed");
    expect(actionLabel("session.failed")).toBe("Sign-in failed");
    expect(actionLabel("user_group.member_added")).toBe("Member added");
    expect(actionLabel("something.new_thing")).toBe("new thing");
  });

  it("sums up what changed", () => {
    expect(
      changeSummary(
        entry({
          changes: { description: { old: "", new: "x" }, branch: { old: null, new: "main" } },
        }),
      ),
    ).toBe("description, branch");
    expect(
      changeSummary(entry({ action: "project.created", changes: { name: "web", path: "/x" } })),
    ).toBe("2 fields");
    expect(
      changeSummary(
        entry({ action: "session.failed", changes: { reason: "wrong username or password" } }),
      ),
    ).toBe("Wrong username or password");
    expect(
      changeSummary(entry({ action: "project.synced", changes: { job: 12, trigger: "webhook" } })),
    ).toBe("#12 · webhook");
  });

  it("links to objects that still have a page", () => {
    expect(objectLink(entry({}))).toBe("/projects/p1");
    expect(objectLink(entry({ action: "project.deleted" }))).toBeNull();
    expect(
      objectLink(
        entry({ object_type: "host", object_id: "h1", parent_type: "inventory", parent_id: "i1" }),
      ),
    ).toBe("/inventories/i1/hosts/h1");
    expect(objectLink(entry({ object_type: "credential" }))).toBeNull();
    expect(
      objectLink(entry({ action: "role.published", object_type: "role", object_id: "r1" })),
    ).toBe("/library/roles/r1");
  });

  it("tells an object's history in sentences", () => {
    const text = (e: Partial<AuditEntry>) =>
      historySentence(entry(e), "project")
        .map((p) => (p.strong ? `*${p.text}*` : p.text))
        .join("");
    expect(
      text({
        action: "grant.created",
        object_type: "grant",
        object_name: "use for group Linux operations on project web",
      }),
    ).toBe("Linux operations granted *Use*");
    expect(
      text({
        action: "grant.created",
        object_type: "grant",
        object_name: "use for team Linux on credential jump",
      }),
    ).toBe("Shared with team *Linux*");
    expect(
      text({
        action: "grant.deleted",
        object_type: "grant",
        object_name: "use for team Linux on credential jump",
      }),
    ).toBe("No longer shared with team *Linux*");
    expect(
      text({
        action: "grant.updated",
        object_type: "grant",
        object_name: "editor for user anna on project web",
        changes: { role: { old: "viewer", new: "editor" } },
      }),
    ).toBe("anna changed from *Viewer* to *Editor*");
    expect(
      text({
        action: "grant.deleted",
        object_type: "grant",
        object_name: "admin for user bob on project web",
      }),
    ).toBe("*Admin* revoked from bob");
    expect(
      text({ changes: { description: { old: "", new: "x" }, branch: { old: null, new: "main" } } }),
    ).toBe("Changed *description, branch*");
    expect(
      text({ action: "project.synced", changes: { trigger: "webhook", branch: "main" } }),
    ).toBe("Sync started on push of *main*");
    expect(
      text({
        action: "webhook_secret.updated",
        object_type: "webhook_secret",
        object_name: "b",
        changes: { name: { old: "a", new: "b" } },
      }),
    ).toBe("Webhook secret *a* renamed to *b*");
  });

  it("describes events for the audit log page", () => {
    const grant = entry({
      action: "grant.created",
      object_type: "grant",
      object_name: "use for group Release engineering on project web",
      changes: { role: "use" },
    });
    expect(eventTitle(grant.action)).toBe("Access granted");
    expect(eventTitle("project.updated")).toBe("Project updated");
    expect(eventResource(grant)).toEqual({ name: "web", type: "Project" });
    expect(eventChange(grant)).toEqual({
      principal: "Release engineering (Group)",
      rows: [{ field: "Role", before: "No direct access", after: "Use" }],
    });
    expect(eventChange(entry({ changes: { branch: { old: null, new: "main" } } })).rows).toEqual([
      { field: "branch", before: "–", after: "main" },
    ]);
    expect(
      eventSource(
        entry({ user_agent: "Mozilla/5.0 (X11; Linux x86_64) Chrome/156.0 Safari/537.36" }),
      ),
    ).toBe("Web UI (Chrome 156 on Linux)");
    expect(eventSource(entry({ user_agent: "curl/8.21.0" }))).toBe("API (curl/8.21.0)");
    // Automation reads apart from a person's browser.
    expect(
      eventSource(
        entry({
          user_agent:
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) HeadlessChrome/131.0.0.0 Safari/537.36",
        }),
      ),
    ).toBe("Web UI (Headless Chrome 131 on Linux)");
  });

  it("says where a sign-in came from instead of repeating the user", () => {
    expect(
      eventSubline(
        entry({
          action: "session.created",
          object_type: "user",
          object_name: "admin",
          source: "10.0.0.5",
          user_agent: "Mozilla/5.0 (X11; Linux x86_64; rv:161.0) Gecko/20100101 Firefox/161.0",
        }),
      ),
    ).toBe("Web UI (Firefox 161 on Linux) · 10.0.0.5");
    expect(eventSubline(entry({}))).toBe("web (Project)");
  });
});

describe("auditCategory", () => {
  it("counts grants, group members and webhook secrets as access", () => {
    expect(auditCategory({ action: "grant.created", object_type: "grant" })).toBe("access");
    expect(auditCategory({ action: "user_group.member_added", object_type: "user_group" })).toBe(
      "access",
    );
    expect(auditCategory({ action: "webhook_secret.created", object_type: "webhook_secret" })).toBe(
      "access",
    );
    expect(auditCategory({ action: "project.updated", object_type: "project" })).toBe(
      "configuration",
    );
    expect(auditCategory({ action: "project.synced", object_type: "project" })).toBe("runs");
  });
});
