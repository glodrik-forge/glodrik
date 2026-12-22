// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Whose a job's run was, after "Launched by" names the schedule, webhook or host request. */

import type { Job } from "./api";

/** A schedule's, a webhook's or a host request's job runs for its template's team (since 0.2.3; a sync, for its
 * object's owner, which the page already names). Older schedule jobs ran with the rights of the schedule's owner,
 * their launched_by. */
export function runsFor(j: Pick<Job, "kind" | "trigger" | "launched_by" | "webhook_info">): string {
  const team = j.kind === "playbook" ? ", for the template's team" : "";
  if (j.webhook_info || j.trigger === "host_request") return team;
  if (j.trigger !== "schedule") return "";
  if (j.launched_by && !j.launched_by.startsWith("schedule (")) {
    return `, with ${j.launched_by}'s rights`;
  }
  return team;
}
