import { useMemo, useState } from "react";
import { api, type ProjectStats } from "../api";
import { ChartCard, statusColors, TimeBars, useChartTokens } from "../charts";
import { TIME_ZONE } from "./format";
import { useLoad } from "./useLoad";
import { dayList } from "../pages/ProjectStats";

const DAY = 24 * 3600e3;

/** The syncs of the last 7 days per day by result, as one card: projects' (GET /api/projects/sync-activity)
 * or inventory sources' (GET /api/inventories/sync-activity). It loads again when `refresh` changes. */
export function SyncActivity({ title, path, orgId, refresh }: {
  title: string; path: string; orgId: string | undefined; refresh?: unknown;
}) {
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
    return api.get<ProjectStats["days"]>(`${path}?${q}`, sig);
  }, [path, orgId, refresh, span]);
  const days = useMemo(() => dayList(activity.data, span.start, span.end), [activity.data, span]);
  const series = (["successful", "failed"] as const).map((k) => ({
    key: k, label: k, color: statusColors(t)[k]!, data: days.map((d) => d[k]),
  }));
  const sum = (k: "successful" | "failed") => days.reduce((n, d) => n + d[k], 0);
  return (
    <ChartCard title={title} aside="Last 7 days"
      legend={series.map((x) => ({ key: x.key, label: x.label, color: x.color, value: sum(x.key) }))}>
      {activity.error ? <p className="glodrik-muted">{activity.error}</p>
        : <TimeBars labels={days.map((d) => d.label)} series={series} height={150} showValues
            label="Syncs per day of the last 7 days, by result" />}
    </ChartCard>
  );
}
