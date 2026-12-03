// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A project's or an inventory's Details charts (design/ui-cli-and-tui.md), from the same filtered API as Job runs:
 * its syncs (a git project's, an inventory's sources'), how they ended and how long they took, and the playbook jobs
 * using it, of the last 30 days. A day or Open list opens them on its Jobs tab. */
import { Alert } from "@patternfly/react-core";
import { useNavigate } from "react-router";
import { api, type ProjectStats } from "../api";
import { dayList, DurationCard, OutcomeCard } from "../components/ActivityCharts";
import { recentDays, TIME_ZONE } from "../components/format";
import { useLoad } from "../components/useLoad";
import { jobsTabLink } from "../projects";

const OF = {
  project: {
    path: "/projects",
    filter: "project",
    syncs: "project syncs",
    syncLabel: "Project sync",
  },
  inventory: {
    path: "/inventories",
    filter: "in_inventory",
    syncs: "source syncs",
    syncLabel: "Source sync",
  },
} as const;

export function DetailsActivity({
  of,
  id,
  syncs: hasSyncs,
  now,
}: {
  of: keyof typeof OF;
  id: string;
  /** Whether it syncs (a git project, an inventory with sources): the sync charts. */
  syncs: boolean;
  now: number;
}) {
  const navigate = useNavigate();
  const { path, filter, syncs: syncNoun, syncLabel } = OF[of];
  const page = `${path}/${id}`;
  const span = recentDays(30, now);
  const query = new URLSearchParams({
    [filter]: id,
    tz: TIME_ZONE,
    start: new Date(span.start).toISOString(),
    end: new Date(span.end).toISOString(),
  });
  const syncs = useLoad(
    (signal) =>
      hasSyncs
        ? api.get<ProjectStats["days"]>(`/job-runs/activity?${query}&template=sync`, signal)
        : Promise.resolve([]),
    [hasSyncs, query.toString()],
  );
  const jobs = useLoad(
    (signal) =>
      api.get<ProjectStats["days"]>(`/job-runs/activity?${query}&template=playbook`, signal),
    [query.toString()],
  );
  const syncDays = dayList(syncs.data, span.start, span.end);
  const jobDays = dayList(jobs.data, span.start, span.end);
  const syncList = { to: jobsTabLink(page, "sync", span), list: syncNoun };
  const jobList = { to: jobsTabLink(page, "playbook", span), list: `jobs using this ${of}` };
  const error = syncs.error ?? jobs.error;
  const subtitle = "Last 30 days";

  return (
    <>
      {error && <Alert variant="danger" isInline title={error} />}
      <div className={hasSyncs ? "glodrik-stats-row" : undefined}>
        {hasSyncs && (
          <>
            <OutcomeCard
              title="Sync outcomes"
              subtitle={subtitle}
              label={`${syncLabel} outcomes per day`}
              days={syncDays}
              link={syncList}
              height={136}
              onDay={(day, status) => navigate(jobsTabLink(page, "sync", day, status))}
            />
            <DurationCard
              title="Sync duration"
              subtitle={subtitle}
              label="Typical sync duration per day"
              days={syncDays}
              link={syncList}
              height={136}
              sync
            />
          </>
        )}
        <OutcomeCard
          title={`Jobs using this ${of}`}
          subtitle={subtitle}
          label={`Playbook job outcomes per day of jobs using this ${of}`}
          days={jobDays}
          link={jobList}
          height={136}
          onDay={(day, status) => navigate(jobsTabLink(page, "playbook", day, status))}
        />
      </div>
    </>
  );
}
