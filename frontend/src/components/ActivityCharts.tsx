// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { useMemo } from "react";
import type { ProjectStats } from "../api";
import { ChartCard, Lines, statusColors, TimeBars, useChartTokens } from "../charts";
import { formatDate, formatSeconds } from "./format";

export const isoDate = (d: Date) =>
  new Date(d.getTime() - d.getTimezoneOffset() * 60e3).toISOString().slice(0, 10);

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
      key: isoDate(d),
      start: d.getTime(),
      end: next.getTime(),
      label: formatDate(d, { year: false }),
      runs: f?.runs ?? 0,
      successful: f?.successful ?? 0,
      failed: f?.failed ?? 0,
      error: f?.error ?? 0,
      canceled: f?.canceled ?? 0,
      median: f?.median_duration ?? null,
      p95: f?.p95_duration ?? null,
    });
    d.setTime(next.getTime());
  }
  return out;
}

/** Per-object figures (the API's by_project: a row per day and project) added up per day for the objects in
 * `only`, as the days the API gives without it. Durations don't add up, so they're left out. */
export function sumDays(
  rows: ProjectStats["days"] | undefined,
  only: Set<string>,
): ProjectStats["days"] | undefined {
  if (!rows) return rows;
  const byDay = new Map<string, ProjectStats["days"][number]>();
  for (const r of rows) {
    if (!r.object_id || !only.has(r.object_id)) continue;
    const d = byDay.get(r.day) ?? {
      day: r.day,
      runs: 0,
      successful: 0,
      failed: 0,
      error: 0,
      canceled: 0,
      median_duration: null,
      p95_duration: null,
    };
    byDay.set(r.day, {
      ...d,
      runs: d.runs + r.runs,
      successful: d.successful + r.successful,
      failed: d.failed + r.failed,
      error: d.error + r.error,
      canceled: d.canceled + r.canceled,
    });
  }
  return [...byDay.values()];
}

export type Day = {
  key: string;
  start: number;
  end: number;
  label: string;
  runs: number;
  successful: number;
  failed: number;
  error: number;
  canceled: number;
  median: number | null;
  p95: number | null;
};

const legendOf = (series: { key: string; label: string; color: string }[], values?: number[]) =>
  series.map((x, i) => ({ key: x.key, label: x.label, color: x.color, value: values?.[i] }));

type ChartProps = {
  days: Day[];
  title: string;
  label: string;
  subtitle?: React.ReactNode;
  link?: { to: string; list: string };
  aside?: React.ReactNode;
  height?: number;
  marks?: { index: number; label: string }[];
};
type Outcome = "successful" | "failed" | "error" | "canceled";

/** Stacked daily outcomes with the same colors on lists, details and Overview. */
export function OutcomeCard({
  days,
  title,
  label,
  subtitle,
  link,
  aside,
  height,
  marks,
  statuses,
  showValues,
  onDay,
}: ChartProps & {
  statuses?: readonly Outcome[];
  showValues?: boolean;
  onDay?: (day: Day, status: string | null) => void;
}) {
  const colors = statusColors(useChartTokens());
  const series = (statuses ?? ["successful", "failed", "error", "canceled"]).map((key) => ({
    key,
    label: key[0]!.toUpperCase() + key.slice(1),
    color: colors[key]!,
    data: days.map((day) => day[key]),
  }));
  return (
    <ChartCard
      title={title}
      subtitle={subtitle}
      link={link}
      aside={aside}
      legend={legendOf(
        series,
        series.map(({ data }) => data.reduce((sum, value) => sum + value, 0)),
      )}
    >
      <TimeBars
        label={label}
        labels={days.map((day) => day.label)}
        series={series}
        marks={marks}
        height={height}
        showValues={showValues}
        onBarClick={onDay ? (index, status) => onDay(days[index]!, status) : undefined}
      />
    </ChartCard>
  );
}

export function DurationCard({
  days,
  title,
  label,
  subtitle,
  link,
  height,
  marks,
  sync,
}: ChartProps & { sync?: boolean }) {
  const t = useChartTokens();
  const typical = {
    key: "median",
    label: sync ? "Typical sync" : "Typical run",
    color: t.median,
    data: days.map((day) => day.median),
  };
  const series = sync
    ? [typical]
    : [
        typical,
        { key: "p95", label: "95% finish within", color: t.p95, data: days.map((day) => day.p95) },
      ];
  return (
    <ChartCard title={title} subtitle={subtitle} link={link} legend={legendOf(series)}>
      <Lines
        label={label}
        labels={days.map((day) => day.label)}
        series={series}
        marks={marks}
        height={height}
        format={formatSeconds}
      />
    </ChartCard>
  );
}

/** Paired charts with new commits marked, on Statistics, Job runs and Overview. */
export function ActivityCharts({
  days,
  commits,
  link,
  onDay,
  height = 190,
  className = "",
  subtitle,
}: {
  days: Day[];
  commits: ProjectStats["commits"];
  link?: { to: string; list: string };
  height?: number;
  className?: string;
  /** What the charts count ("Jobs and syncs"), where it can differ. */
  subtitle?: string;
  onDay: (day: Day, status: string | null) => void;
}) {
  const marks = useMemo(
    () =>
      commits.flatMap((c) => {
        const index = days.findIndex((d) => d.key === isoDate(new Date(c.time)));
        return index < 0
          ? []
          : [
              {
                index,
                label: `New commit ${c.revision.slice(0, 10)}${c.branch ? ` on ${c.branch}` : ""}`,
              },
            ];
      }),
    [commits, days],
  );
  return (
    <div className={`glodrik-stats-row glodrik-stats-row-wide ${className}`}>
      <OutcomeCard
        title="Job activity"
        subtitle={subtitle}
        days={days}
        link={link}
        marks={marks}
        height={height}
        onDay={onDay}
        label="Finished jobs per day by status; select a bar for its job runs"
      />
      <DurationCard
        title="Execution duration"
        subtitle={subtitle}
        days={days}
        marks={marks}
        height={height}
        label="Typical run and the time 95% of runs finish within, per day"
      />
    </div>
  );
}
