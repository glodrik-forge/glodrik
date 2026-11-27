import { useMemo, useState } from "react";
import { api, type ProjectStats } from "../api";
import { ChartCard, statusColors, TimeBars, useChartTokens } from "../charts";
import { TIME_ZONE } from "./format";
import { useLoad } from "./useLoad";
import { dayList, sumDays } from "./ActivityCharts";

const DAY = 24 * 3600e3;

/** Runs of the last 7 days per day by result, as one card: projects' syncs (GET /api/projects/sync-activity),
 * inventory sources' (GET /api/inventories/sync-activity) or templates' jobs (GET /api/templates/activity), with
 * params narrowing them (a team, a folder). It loads again when `refresh` changes. With `only` (projects' syncs),
 * it counts the syncs of those projects alone: the ones a list's search and filters leave (by_project). */
export function ActivityCard({ title, subtitle, path, orgId, params = {}, noun = "Syncs", refresh, only }: {
  title: string; subtitle?: React.ReactNode; path: string; orgId: string | undefined; params?: Record<string, string>;
  /** What the bars count, for screen readers: "Syncs", "Jobs". */
  noun?: string; refresh?: unknown; only?: string[];
}) {
  const extra = new URLSearchParams({ ...params, ...(only ? { by_project: "true" } : {}) }).toString();
  const onlyKey = only ? [...only].sort().join(",") : null;
  const t = useChartTokens();
  // The last 7 days: today and the 6 before, in the viewer's time zone.
  const [span] = useState(() => {
    const end = Math.ceil(Date.now() / 60e3) * 60e3;
    const first = new Date(end - 6 * DAY);
    first.setHours(0, 0, 0, 0);
    return { start: first.getTime(), end };
  });
  const activity = useLoad((sig) => {
    const q = new URLSearchParams({ start: new Date(span.start).toISOString(), end: new Date(span.end).toISOString(), tz: TIME_ZONE });
    if (orgId) q.set("organization", orgId);
    return api.get<ProjectStats["days"]>(`${path}?${q}${extra ? `&${extra}` : ""}`, sig);
  }, [path, orgId, extra, refresh, span]);
  const days = useMemo(() => dayList(onlyKey === null ? activity.data : sumDays(activity.data, new Set(onlyKey.split(","))),
    span.start, span.end), [activity.data, span, onlyKey]);
  const series = (["successful", "failed"] as const).map((k) => ({
    key: k, label: k[0]!.toUpperCase() + k.slice(1), color: statusColors(t)[k]!, data: days.map((d) => d[k]),
  }));
  const sum = (k: "successful" | "failed") => days.reduce((n, d) => n + d[k], 0);
  return (
    <ChartCard title={title} subtitle={subtitle} aside={subtitle ? undefined : "Last 7 days"}
      legend={series.map((x) => ({ key: x.key, label: x.label, color: x.color, value: sum(x.key) }))}>
      {activity.error ? <p className="glodrik-muted">{activity.error}</p>
        : <TimeBars labels={days.map((d) => d.label)} series={series} height={110} showValues
            label={`${noun} per day of the last 7 days, by result`} />}
    </ChartCard>
  );
}
