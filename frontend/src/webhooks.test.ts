// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { JobWebhook } from "./api";
import { commitStatusText, webhookLabel } from "./webhooks";

const push: JobWebhook = {
  source: "github",
  secret: "ci",
  event: "push",
  branch: null,
  commit: "c".repeat(40),
  reports_status: true,
  status_error: null,
  vars: [],
};

describe("webhookLabel", () => {
  it("names the caller, the event and the secret", () => {
    expect(webhookLabel(push)).toBe("Webhook: GitHub Enterprise push (secret ci)");
    expect(webhookLabel({ ...push, source: "gitea", event: "pull_request" })).toBe(
      "Webhook: Gitea or Forgejo pull request (secret ci)",
    );
    expect(webhookLabel({ ...push, source: "generic", event: "generic", secret: null })).toBe(
      "Webhook: call",
    );
  });
});

describe("commitStatusText", () => {
  const sent = {
    state: "failure",
    status: "sent",
    attempts: 1,
    last_error: null,
    sent_at: "x",
  } as const;
  it("says what the commit was told, or why not", () => {
    expect(commitStatusText(push, sent)).toEqual({ text: "Reported: failed", muted: false });
    expect(commitStatusText(push, null)).toEqual({ text: "Not reported yet", muted: true });
    expect(
      commitStatusText(push, { ...sent, state: "pending", status: "pending", last_error: "403" }),
    ).toEqual({ text: "Reporting pending, retrying: 403", muted: false });
    expect(
      commitStatusText({ ...push, reports_status: false, status_error: "another server" }, null),
    ).toEqual({ text: "Not reported: another server", muted: true });
  });
});
