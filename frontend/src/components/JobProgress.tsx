// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import { Spinner } from "@patternfly/react-core";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { api, FINISHED, type Job, type JobTask } from "../api";
import { formatDuration } from "./format";
import { useLiveRefresh } from "./useLiveRefresh";
import { useLoad } from "./useLoad";

interface Sync {
  id: string;
  /** null: the user can't see it. */
  job: Job | null;
  /** The task it's at. */
  task: string | null;
}

async function loadSync(id: string, signal: AbortSignal): Promise<Sync> {
  const job = await api.get<Job>(`/jobs/${id}`, signal).catch(() => null);
  const tasks =
    job?.status === "running"
      ? await api.get<JobTask[]>(`/jobs/${id}/tasks`, signal).catch(() => [])
      : [];
  return { id, job, task: tasks.at(-1)?.task ?? null };
}

function Line({ children }: { children: ReactNode }) {
  return (
    <div className="glodrik-job-progress">
      <Spinner size="md" aria-hidden="true" />
      <span>{children}</span>
    </div>
  );
}

/** What happens before a job's output starts: the syncs it waits for, each a job of its own, the worker it's
 * queued on, or what that does (pulling the image, reading the project). */
export function JobProgress({ job, live, now }: { job: Job; live: boolean; now: number }) {
  const waiting = job.status === "waiting";
  const ids = waiting
    ? [...(job.sync_job_id ? [job.sync_job_id] : []), ...job.inventory_sync_ids].join(",")
    : "";
  const syncs = useLoad(
    (s) => Promise.all((ids ? ids.split(",") : []).map((id) => loadSync(id, s))),
    [ids],
  );
  useLiveRefresh(waiting && live, 3000, syncs.reload);
  if (job.status === "running" && job.step) {
    return (
      <Line>
        {job.step} · {formatDuration(job.step_started_at ?? null, null, now)}
      </Line>
    );
  }
  if (job.status === "pending" && !job.pending_reason && job.assigned_worker) {
    return <Line>Queued on the worker {job.assigned_worker}</Line>;
  }
  if (!waiting) return null;
  return (
    <>
      {(syncs.data ?? [])
        .filter(({ job: sync }) => !sync || !FINISHED.includes(sync.status))
        .map(({ id, job: sync, task }) => {
          const what = id === job.sync_job_id ? "project" : "inventory";
          if (!sync) return <Line key={id}>Syncing the {what} first</Line>;
          const doing = task ?? sync.step ?? sync.pending_reason;
          return (
            <Line key={id}>
              Syncing the {what} first:{" "}
              <Link to={`/jobs/${id}`}>
                {sync.template_name} #{sync.number}
              </Link>
              {doing && ` · ${doing}`}
              {sync.started_at && ` · ${formatDuration(sync.started_at, null, now)}`}
            </Line>
          );
        })}
    </>
  );
}
