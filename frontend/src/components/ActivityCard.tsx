// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { useMemo } from "react";
import { api, type ProjectStats } from "../api";
import { ChartCard } from "../charts";
import { dayList, OutcomeCard, sumDays } from "./ActivityCharts";
import { recentDays, TIME_ZONE } from "./format";
import { useLoad } from "./useLoad";

/** Runs of the last 7 days per day by result, as one card: projects' syncs (GET /api/projects/sync-activity),
 * inventory sources' (GET /api/inventories/sync-activity) or templates' jobs (GET /api/templates/activity), with
 * params narrowing them (a team, a folder). It loads again when `refresh` changes. With `only`,
 * it counts the syncs of just the objects a list's search and filters leave. */
export function ActivityCard({
  title,
  subtitle,
  path,
  orgId,
  params = {},
  noun = "Syncs",
  refresh,
  only,
  groupBy = "project",
  none = false,
}: {
  title: string;
  subtitle?: React.ReactNode;
  path: string;
  orgId: string | undefined;
  params?: Record<string, string>;
  /** What the bars count, for screen readers: "Syncs", "Jobs". */
  noun?: string;
  refresh?: unknown;
  only?: string[];
  groupBy?: "project" | "inventory" | "source";
  /** Nothing to count (a place that holds nothing, such as the organization's own top level): empty days, no request. */
  none?: boolean;
}) {
  const extra = new URLSearchParams({
    ...params,
    ...(only ? { [`by_${groupBy}`]: "true" } : {}),
  }).toString();
  const onlyKey = only ? [...only].sort().join(",") : null;
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  const span = useMemo(() => recentDays(7, Date.now()), [refresh]);
  const activity = useLoad(
    (sig) => {
      const q = new URLSearchParams({
        start: new Date(span.start).toISOString(),
        end: new Date(span.end).toISOString(),
        tz: TIME_ZONE,
      });
      if (orgId) q.set("organization", orgId);
      return none
        ? Promise.resolve([])
        : api.get<ProjectStats["days"]>(`${path}?${q}${extra ? `&${extra}` : ""}`, sig);
    },
    [path, orgId, extra, refresh, span.start, span.end, none],
  );
  const days = useMemo(
    () =>
      dayList(
        onlyKey === null ? activity.data : sumDays(activity.data, new Set(onlyKey.split(","))),
        span.start,
        span.end,
      ),
    [activity.data, span, onlyKey],
  );
  const aside = subtitle ? undefined : "Last 7 days";
  return activity.error ? (
    <ChartCard title={title} subtitle={subtitle} aside={aside}>
      <p className="glodrik-muted">{activity.error}</p>
    </ChartCard>
  ) : (
    <OutcomeCard
      title={title}
      days={days}
      subtitle={subtitle}
      aside={aside}
      statuses={["successful", "failed", "error"]}
      height={110}
      showValues
      label={`${noun} per day of the last 7 days, by result`}
    />
  );
}
