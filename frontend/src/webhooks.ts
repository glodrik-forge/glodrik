// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Launch by webhook's words: who calls a template's webhook, what launched a job, what its commit was told. */

import type { CommitStatus, JobWebhook, WebhookSource } from "./api";

export const WEBHOOK_SOURCES: Record<WebhookSource, string> = {
  generic: "Any system",
  github: "GitHub Enterprise",
  gitlab: "GitLab",
  gitea: "Gitea or Forgejo",
  bitbucket: "Bitbucket Data Center",
};
export const GIT_SOURCES: WebhookSource[] = ["github", "gitlab", "gitea", "bitbucket"];

/** How a caller of this source sends the secret. */
export const SECRET_USE: Record<WebhookSource, string> = {
  generic:
    "Authorization: Bearer <secret>, or an HMAC-SHA256 (X-Hub-Signature-256) or HMAC-SHA512 (X-Hook-Signature) signature of the body",
  github: "As the webhook's secret",
  gitlab: "As the webhook's secret token",
  gitea: "As the webhook's secret",
  bitbucket: "As the webhook's secret",
};

const EVENTS: Record<JobWebhook["event"], string> = {
  generic: "call",
  push: "push",
  pull_request: "pull request",
};

/** What launched a webhook job: "Webhook: GitHub push (secret ci)". */
export function webhookLabel(w: JobWebhook): string {
  const what = w.source === "generic" ? "call" : `${WEBHOOK_SOURCES[w.source]} ${EVENTS[w.event]}`;
  return `Webhook: ${what}${w.secret ? ` (secret ${w.secret})` : ""}`;
}

const STATE_WORDS: Record<CommitStatus["state"], string> = {
  pending: "pending",
  success: "passed",
  failure: "failed",
  error: "couldn't run",
  canceled: "canceled",
};

/** What the git server was told about the job's result at the commit, or why nothing is (muted). */
export function commitStatusText(
  w: JobWebhook,
  c: CommitStatus | null,
): { text: string; muted: boolean } {
  if (!w.reports_status) {
    return {
      text: w.status_error ? `Not reported: ${w.status_error}` : "Not reported",
      muted: true,
    };
  }
  if (!c) return { text: "Not reported yet", muted: true };
  const word = STATE_WORDS[c.state];
  if (c.status === "sent") return { text: `Reported: ${word}`, muted: false };
  if (c.status === "failed") {
    return { text: `Not reported (${word}): ${c.last_error ?? "failed"}`, muted: false };
  }
  return {
    text: c.last_error ? `Reporting ${word}, retrying: ${c.last_error}` : `Reporting ${word}`,
    muted: false,
  };
}
