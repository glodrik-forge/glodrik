import { useMemo } from "react";
import type { ProjectStats } from "../api";
import { ChartCard, Lines, statusColors, TimeBars, useChartTokens } from "../charts";
import { formatSeconds } from "./format";

const isoDate = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60e3).toISOString().slice(0, 10);

/** One entry per local day from start to end (the API counts in the same time zone), gaps as zero. */
export function dayList(days: ProjectStats["days"] | undefined, start: number, end: number): Day[] {
  const byDay = new Map((days ?? []).map((x) => [x.day, x]));
  const out: Day[] = [];
  const d = new Date(start);
  d.setHours(0, 0, 0, 0);
  while (d.getTime() < end) {
    const next = new Date(d);
    next.setDate(d.getDate() + 1);
    const f = byDay.get(isoDate(d));
    out.push({
      key: isoDate(d), start: d.getTime(), end: next.getTime(),
      label: d.toLocaleDateString(undefined, { day: "numeric", month: "short" }),
      runs: f?.runs ?? 0, successful: f?.successful ?? 0, failed: f?.failed ?? 0, canceled: f?.canceled ?? 0,
      median: f?.median_duration ?? null, p95: f?.p95_duration ?? null,
    });
    d.setTime(next.getTime());
  }
  return out;
}

/** Per-object figures (the API's by_project: a row per day and project) added up per day for the objects in
 * `only`, as the days the API gives without it. Durations don't add up, so they're left out. */
export function sumDays(rows: ProjectStats["days"] | undefined, only: Set<string>): ProjectStats["days"] | undefined {
  if (!rows) return rows;
  const byDay = new Map<string, ProjectStats["days"][number]>();
  for (const r of rows) {
    if (!r.object_id || !only.has(r.object_id)) continue;
    const d = byDay.get(r.day) ?? { day: r.day, runs: 0, successful: 0, failed: 0, canceled: 0, median_duration: null, p95_duration: null };
    byDay.set(r.day, { ...d, runs: d.runs + r.runs, successful: d.successful + r.successful,
      failed: d.failed + r.failed, canceled: d.canceled + r.canceled });
  }
  return [...byDay.values()];
}

export type Day = {
  key: string; start: number; end: number; label: string; runs: number; successful: number; failed: number;
  canceled: number; median: number | null; p95: number | null;
};

const legendOf = (series: { key: string; label: string; color: string }[], values?: number[]) =>
  series.map((x, i) => ({ key: x.key, label: x.label, color: x.color, value: values?.[i] }));

/** Job activity by status and execution duration over the days, new commits marked: on the Statistics and
 * the Job runs tab and Overview. onDay: a bar (with its status) or a day's column (without). */
export function ActivityCharts({ days, commits, link, onDay, height = 190, className = "" }: {
  days: Day[]; commits: ProjectStats["commits"]; link?: { to: string; list: string }; height?: number; className?: string;
  onDay: (day: Day, status: string | null) => void;
}) {
  const t = useChartTokens();
  const colors = statusColors(t);
  const labels = days.map((d) => d.label);
  const marks = useMemo(() => commits.flatMap((c) => {
    const index = days.findIndex((d) => d.key === isoDate(new Date(c.time)));
    return index < 0 ? [] : [{ index, label: `New commit ${c.revision.slice(0, 10)}${c.branch ? ` on ${c.branch}` : ""}` }];
  }), [commits, days]);
  const activity = useMemo(() => (["successful", "failed", "canceled"] as const).map((k) => ({
    key: k, label: k[0]!.toUpperCase() + k.slice(1), color: colors[k]!, data: days.map((d) => d[k]),
  })), [days, colors]);
  const durations = useMemo(() => [
    { key: "median", label: "Typical run", color: t.median, data: days.map((d) => d.median) },
    { key: "p95", label: "95% finish within", color: t.teal, data: days.map((d) => d.p95) },
  ], [days, t]);
  const total = (k: "successful" | "failed" | "canceled") => days.reduce((n, d) => n + d[k], 0);
  return (
    <div className={`glodrik-stats-row glodrik-stats-row-wide ${className}`}>
      <ChartCard title="Job activity" link={link} legend={legendOf(activity, [total("successful"), total("failed"), total("canceled")])}>
        <TimeBars label="Finished jobs per day by status; select a bar for its job runs" labels={labels} series={activity}
          marks={marks} height={height} onBarClick={(i, k) => onDay(days[i]!, k)} />
      </ChartCard>
      <ChartCard title="Execution duration" legend={legendOf(durations)}>
        <Lines label="Typical run and the time 95% of runs finish within, per day" labels={labels} series={durations} marks={marks}
          height={height} format={(n) => formatSeconds(n)} />
      </ChartCard>
    </div>
  );
}
