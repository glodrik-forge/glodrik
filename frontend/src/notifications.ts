// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Notifiers: who hears about jobs and syncs (docs: design/notifications.md). Shared by the list, the form and the
// notifier's page.
import type { Notification, Notifier, Subscription } from "./api";

export const EMAIL = /^[^@\s<>"',;]+@[^@\s<>"',;]+\.[^@\s<>"',;]+$/;
export const SLACK_WEBHOOK = /^https:\/\/hooks\.slack(-gov)?\.com\/services\/\S+$/;
export const TEAMS_WEBHOOK =
  /^https:\/\/[^\s/]+\.(logic\.azure\.com|powerplatform\.com|logic\.azure\.us|powerautomate\.us)(:\d+)?\/\S+$/i;

/** The types as menu options, in the form's order. */
export const KIND_OPTIONS: { value: Notifier["kind"]; label: string }[] = [
  { value: "email", label: "E-mail" },
  { value: "teams", label: "Microsoft Teams" },
  { value: "slack", label: "Slack" },
];

/** What a type does: the Type's help. */
export const KIND_HELP: Record<Notifier["kind"], string> = {
  email:
    "Mails a list of people through a mail server credential, and whoever launched the job if you like.",
  teams:
    "Posts to a Teams channel through a Workflows webhook, optionally with a Microsoft Entra app's token.",
  slack: "Posts to a Slack channel through a Slack app's incoming webhook.",
};

/** "a@x.com, b@y.com\nc@z.com" → addresses; null if one isn't an address. */
export function parseRecipients(text: string): string[] | null {
  const parts = text.split(/[\s,;]+/).filter(Boolean);
  return parts.every((p) => EMAIL.test(p)) ? [...new Set(parts)] : null;
}

/** Who a notifier reaches, in words: the list's To and its page. */
export function audience(n: Notifier): string {
  if (n.kind === "slack") return "The webhook's channel";
  if (n.kind === "teams") return "The workflow's channel";
  const to = [...n.recipients, ...(n.notify_launcher ? ["whoever launched the job"] : [])];
  return to.join(", ") || "Nobody";
}

export const SCOPE_WORDS: Record<string, string> = {
  organization: "Organization",
  team: "Team",
  folder: "Folder",
  template: "Template",
  project: "Project",
  inventory: "Inventory",
};

/** Where a place a notifier is attached to opens. */
export function scopeLink(x: Subscription): string {
  switch (x.scope_type) {
    case "template":
      return `/templates/${x.scope_id}?tab=notifications`;
    case "project":
      return `/projects/${x.scope_id}?tab=notifications`;
    case "inventory":
      return `/inventories/${x.scope_id}?tab=notifications`;
    case "folder":
      return `/templates?folder=${x.scope_id}`;
    case "team":
      return `/templates?team=${x.scope_id}`;
    default:
      return "/organization?tab=notifications";
  }
}

/** A notification's status: what the Deliveries chart, filter and badges say. */
export type Delivery = Notification["status"];
export const DELIVERIES: Delivery[] = ["sent", "failed", "pending"];
export const DELIVERY_LABELS: Record<Delivery, string> = {
  sent: "Sent",
  failed: "Failed",
  pending: "Waiting",
};

/** Whether a notifier had deliveries of a status in the last 30 days (the list's Deliveries filter). */
export const delivered = (n: Notifier, d: Delivery) => (n.deliveries?.[d] ?? 0) > 0;

/** The last 30 days' deliveries in words: "3 sent · 1 failed", "Nothing" without any. */
export function deliverySummary(n: Notifier): string {
  const parts = DELIVERIES.filter((d) => delivered(n, d)).map(
    (d) => `${n.deliveries![d]} ${DELIVERY_LABELS[d].toLowerCase()}`,
  );
  return parts.join(" · ") || "Nothing";
}
