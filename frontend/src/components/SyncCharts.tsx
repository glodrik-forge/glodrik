// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { ChartCard, Legend, ShareBar, useChartTokens } from "../charts";
import { type ProjectState, STATE_LABELS } from "../projects";
import { ActivityCard } from "./ActivityCard";

/** Above a list of things that sync (projects, remote sources), for those the search and filters leave: their
 * states as one bar, its legend setting the status filter; and their syncs of the last 7 days per day by result
 * (activity: e.g. GET /api/projects/sync-activity, grouped by groupBy), loaded again on each live update except
 * while syncs run, and once they're done (refresh). */
export function SyncCharts({
  title,
  label,
  activity,
  groupBy,
  counts,
  hasLocal = false,
  only,
  states,
  onState,
  refresh,
  orgId,
}: {
  /** The state bar's title: "Project source status". */
  title: string;
  /** What's counted, for screen readers: "Projects". */
  label: string;
  activity: string;
  groupBy: "project" | "source";
  counts: Record<ProjectState, number>;
  hasLocal?: boolean;
  only: string[];
  states: string[];
  onState: (s: ProjectState) => void;
  refresh: unknown;
  orgId: string | undefined;
}) {
  const t = useChartTokens();
  const colors: Record<ProjectState, string> = {
    synced: t.success,
    syncing: t.progress,
    failed: t.danger,
    never: t.neutral,
    local: t.local,
  };
  const parts = (["synced", "syncing", "failed", "never", "local"] as ProjectState[])
    .filter((st) => st !== "local" || hasLocal) // also at 0 under a status filter, to switch to it
    .map((st) => ({ key: st, label: STATE_LABELS[st], color: colors[st], value: counts[st] }));
  return (
    <div className="glodrik-stats-row glodrik-stats-row-two glodrik-page-charts">
      <ChartCard title={title}>
        <div className="glodrik-share">
          <ShareBar
            parts={parts}
            label={`${label} by state`}
            onPartClick={(k) => onState(k as ProjectState)}
          />
          <Legend
            direction="row"
            label={`${label} by state: filter the list`}
            selected={states}
            items={parts}
            onSelect={(k) => onState(k as ProjectState)}
          />
        </div>
      </ChartCard>
      <ActivityCard
        title="Sync activity"
        path={activity}
        orgId={orgId}
        refresh={refresh}
        only={only}
        groupBy={groupBy}
      />
    </div>
  );
}
