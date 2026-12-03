// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { Notifier, Subscription } from "./api";
import { audience, deliverySummary, delivered, parseRecipients, scopeLink } from "./notifications";

const notifier = (over: Partial<Notifier> = {}): Notifier =>
  ({
    id: "n",
    name: "ops",
    description: "",
    kind: "email",
    credential_id: "c",
    sender: "glodrik@example.com",
    has_webhook_url: false,
    webhook_host: null,
    recipients: [],
    notify_launcher: false,
    timezone: "UTC",
    include_output: true,
    created_at: "",
    organization_id: "o",
    team_id: null,
    ...over,
  }) as Notifier;

describe("notifiers", () => {
  it("reads addresses one per line or with commas", () => {
    expect(parseRecipients("a@example.com\nb@example.com, a@example.com")).toEqual([
      "a@example.com",
      "b@example.com",
    ]);
    expect(parseRecipients("")).toEqual([]);
    expect(parseRecipients("a@example.com, nope")).toBeNull();
  });

  it("says whom it reaches", () => {
    expect(audience(notifier({ recipients: ["a@example.com"], notify_launcher: true }))).toBe(
      "a@example.com, whoever launched the job",
    );
    expect(audience(notifier())).toBe("Nobody");
    expect(audience(notifier({ kind: "slack" }))).toBe("The webhook's channel");
  });

  it("sums up the last 30 days' deliveries", () => {
    const n = notifier({ deliveries: { sent: 3, failed: 1, pending: 0 } });
    expect(deliverySummary(n)).toBe("3 sent · 1 failed");
    expect(delivered(n, "failed")).toBe(true);
    expect(delivered(n, "pending")).toBe(false);
    expect(deliverySummary(notifier({ deliveries: { sent: 0, failed: 0, pending: 0 } }))).toBe(
      "Nothing",
    );
  });

  it("opens the place it's attached to on its Notifications tab", () => {
    const sub = (scope_type: string) => ({ scope_type, scope_id: "x" }) as Subscription;
    expect(scopeLink(sub("template"))).toBe("/templates/x?tab=notifications");
    expect(scopeLink(sub("organization"))).toBe("/organization?tab=notifications");
  });
});
