// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Project details activity (design/ui-cli-and-tui.md), from the same filtered API as Job runs. */
import { Alert } from "@patternfly/react-core";
import { useNavigate } from "react-router";
import { api, type Project, type ProjectStats } from "../api";
import { dayList, DurationCard, OutcomeCard } from "../components/ActivityCharts";
import { recentDays, TIME_ZONE } from "../components/format";
import { useLoad } from "../components/useLoad";
import { projectActivityLink } from "../projects";

export function ProjectActivity({ project, now }: { project: Project; now: number }) {
  const navigate = useNavigate();
  const span = recentDays(30, now);
  const git = project.kind === "git";
  const query = new URLSearchParams({ project: project.id, tz: TIME_ZONE,
    start: new Date(span.start).toISOString(), end: new Date(span.end).toISOString() });
  const syncs = useLoad((signal) => git
    ? api.get<ProjectStats["days"]>(`/job-runs/activity?${query}&template=sync`, signal)
    : Promise.resolve([]), [git, query.toString()]);
  const jobs = useLoad((signal) => api.get<ProjectStats["days"]>(`/job-runs/activity?${query}&template=playbook`, signal),
    [query.toString()]);
  const syncDays = dayList(syncs.data, span.start, span.end);
  const jobDays = dayList(jobs.data, span.start, span.end);
  const syncList = { to: projectActivityLink(project.id, "sync", span), list: "project syncs" };
  const jobList = { to: projectActivityLink(project.id, "playbook", span), list: "jobs using this project" };
  const error = syncs.error ?? jobs.error;
  const subtitle = "Last 30 days";

  return (
    <>
      {error && <Alert variant="danger" isInline title={error} />}
      <div className={git ? "glodrik-stats-row" : undefined}>
        {git && <>
          <OutcomeCard title="Sync outcomes" subtitle={subtitle} label="Project sync outcomes per day"
            days={syncDays} link={syncList} height={136}
            onDay={(day, status) => navigate(projectActivityLink(project.id, "sync", day, status))} />
          <DurationCard title="Sync duration" subtitle={subtitle} label="Typical sync duration per day"
            days={syncDays} link={syncList} height={136} sync />
        </>}
        <OutcomeCard title="Jobs using this project" subtitle={subtitle} label="Project playbook job outcomes per day"
          days={jobDays} link={jobList} height={136}
          onDay={(day, status) => navigate(projectActivityLink(project.id, "playbook", day, status))} />
      </div>
    </>
  );
}
