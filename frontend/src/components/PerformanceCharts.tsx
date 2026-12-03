// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A component's performance graphs from the metrics store (performance.ts; docs: design/observability.md, "In the
 * UI"), above a topology tab's list: which component, the period, then its graphs. The choice is in the URL. */

import {
  ToggleGroup,
  ToggleGroupItem,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
} from "@patternfly/react-core";
import { useMemo } from "react";
import { useSearchParams } from "react-router";
import { api } from "../api";
import { ChartCard, Lines, useChartTokens } from "../charts";
import { MenuSelect } from "./FormCard";
import { formatClock, formatDate } from "./format";
import { useLiveRefresh } from "./useLiveRefresh";
import { useLoad } from "./useLoad";
import "./performance-charts.css";
import {
  axis,
  COMPONENT,
  formatValue,
  GRAPHS,
  type MetricSeries,
  namesOf,
  PERIODS,
  type PerfGraph,
  type PerfKind,
  type PerfPeriod,
  shape,
} from "../performance";

/** A component to choose: its kind and its instance in the store (none: every instance's, as a gateway's figures
 * come from every worker), and the labels its series have (a gateway's id). */
export interface PerfChoice {
  key: string;
  label: string;
  kind: PerfKind;
  instance?: string;
  labels?: Record<string, string>;
}

function Graph({
  graph,
  series,
  period,
  times: grid,
}: {
  graph: PerfGraph;
  series: MetricSeries[];
  period: PerfPeriod;
  times: number[];
}) {
  const t = useChartTokens();
  const { times, lines } = useMemo(() => shape(graph, series, grid), [graph, series, grid]);
  const palette = [t.blue, t.teal, t.warning, t.success, t.neutral];
  const short = period === "1h" || period === "24h";
  const labels = times.map((at) =>
    short ? formatClock(at) : `${formatDate(at, { year: false })} ${formatClock(at)}`,
  );
  const titles = times.map(
    (at) => `${formatDate(at)} ${formatClock(at, { seconds: period === "1h" })}`,
  );
  const chart = lines.map((l, i) => ({
    key: l.label,
    label: l.label,
    data: l.data,
    color:
      l.tone === "danger"
        ? t.danger
        : l.tone === "neutral"
          ? t.neutral
          : palette[i % palette.length],
  }));
  const format = (v: number) => formatValue(graph.format, v);
  return (
    <ChartCard
      title={graph.title}
      legend={
        chart.length > 1
          ? chart.map((c) => ({ key: c.key, label: c.label, color: c.color }))
          : undefined
      }
    >
      {times.length ? (
        <Lines
          label={graph.title}
          labels={labels}
          titles={titles}
          series={chart}
          format={format}
          height={180}
          empty="No value"
        />
      ) : (
        <div className="glodrik-muted glodrik-perf-empty">No figures in this period</div>
      )}
    </ChartCard>
  );
}

/** live: refreshed every 15 s, as the store gets a value (the page's Live updates). */
export function PerformanceCharts({ choices, live }: { choices: PerfChoice[]; live: boolean }) {
  const [params, setParams] = useSearchParams();
  const chosen = choices.find((c) => c.key === params.get("component")) ?? choices[0];
  const period = (PERIODS.find((p) => p.key === params.get("period"))?.key ?? "1h") as PerfPeriod;
  const set = (k: string, v: string) => {
    const next = new URLSearchParams(params);
    next.set(k, v);
    setParams(next, { replace: true });
  };
  const data = useLoad(
    (s) => {
      if (!chosen) return Promise.resolve([] as MetricSeries[]);
      const q = new URLSearchParams({ component: COMPONENT[chosen.kind], period });
      if (chosen.instance) q.set("instance", chosen.instance);
      for (const [k, v] of Object.entries(chosen.labels ?? {})) q.append("label", `${k}=${v}`);
      for (const n of namesOf(chosen.kind)) q.append("name", n);
      return api.get<MetricSeries[]>(`/metrics?${q}`, s);
    },
    [chosen?.key, period],
  );
  useLiveRefresh(live, 15_000, data.reload);
  // The period's whole time axis, as of the last load: every graph alike, and gaps where nothing was measured.
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  const grid = useMemo(() => axis(period, Date.now()), [period, data.data]);
  if (!chosen) return null;
  return (
    <section className="glodrik-perf" aria-label="Performance">
      <Toolbar className="glodrik-perf-toolbar">
        <ToolbarContent>
          <ToolbarItem className="glodrik-toolbar-select">
            <MenuSelect
              id="perf-component"
              ariaLabel="Component"
              value={chosen.key}
              options={choices.map((c) => ({ value: c.key, label: c.label }))}
              onChange={(v) => set("component", v)}
            />
          </ToolbarItem>
          <ToolbarGroup align={{ default: "alignEnd" }}>
            <ToolbarItem>
              <ToggleGroup aria-label="Period">
                {PERIODS.map((p) => (
                  <ToggleGroupItem
                    key={p.key}
                    text={p.label}
                    isSelected={period === p.key}
                    onChange={() => set("period", p.key)}
                  />
                ))}
              </ToggleGroup>
            </ToolbarItem>
          </ToolbarGroup>
        </ToolbarContent>
      </Toolbar>
      <div className="glodrik-stats-row">
        {GRAPHS[chosen.kind].map((g) => (
          <Graph key={g.title} graph={g} series={data.data ?? []} period={period} times={grid} />
        ))}
      </div>
    </section>
  );
}
