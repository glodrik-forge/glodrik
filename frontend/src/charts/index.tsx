// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Glodrik's charts (docs: design/jobs-and-insights.md, "Charts: Glodrik's own"): one look for every chart, on
// EChart (Chart.tsx). Pages pass data and colours by meaning (statusColors, CATEGORICAL), never options.
import { useCallback, useMemo, useState } from "react";
import {
  axis,
  baseOption,
  type ChartTokens,
  type ECElementEvent,
  EChart,
  useChartTokens,
} from "./Chart";
import { Legend } from "./Legend";
import "./charts.css";

export { type ChartTokens, ChartTone, type Tone, useChartTokens } from "./Chart";
export { ChartCard } from "./ChartCard";
export { Legend } from "./Legend";

export interface Series<Value = number> {
  key: string;
  label: string;
  color: string;
  data: Value[];
}

/** A #rrggbb colour with an alpha, for ECharts (canvas has no color-mix). */
function withAlpha(hex: string, a: number): string {
  const m = hex.match(/^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i);
  return m
    ? `rgba(${parseInt(m[1]!, 16)}, ${parseInt(m[2]!, 16)}, ${parseInt(m[3]!, 16)}, ${a})`
    : hex;
}

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const dot = (color: string) =>
  `<span style="display:inline-block;width:0.6em;height:0.6em;border-radius:2px;margin-inline-end:0.45em;background:${color}"></span>`;

/** Bars over days (or weeks), stacked by series; marks are vertical lines at a bar with a note. A click on a
 * bar gives its series, one elsewhere in its column none: that day as a whole. */
export function TimeBars({
  labels,
  titles,
  series,
  height = 200,
  onBarClick,
  marks = [],
  label,
  format = String,
  showValues = false,
}: {
  labels: string[];
  titles?: string[];
  series: Series[];
  height?: number;
  label: string;
  onBarClick?: (index: number, series: string | null) => void;
  marks?: { index: number; label: string }[];
  format?: (n: number) => string;
  /** Each part's count inside it, for few bars with small counts (a week of syncs). */
  showValues?: boolean;
}) {
  const t = useChartTokens();
  const plotClick = useCallback(
    (
      pixel: [number, number],
      chart: {
        containPixel: (f: object, p: number[]) => boolean;
        convertFromPixel: (f: object, p: number[]) => number[];
      },
    ) => {
      if (!onBarClick || !chart.containPixel({ gridIndex: 0 }, pixel)) return;
      const i = Math.round(chart.convertFromPixel({ gridIndex: 0 }, pixel)[0]!);
      if (i >= 0 && i < labels.length) onBarClick(i, null);
    },
    [onBarClick, labels.length],
  );
  const option = useMemo(() => {
    // Values inside parts only where they fit: about 14 px of the plot's height.
    const top = Math.max(
      1,
      ...labels.map((_, i) => series.reduce((n, s) => n + (s.data[i] ?? 0), 0)),
    );
    const fits = (v: number) => v / top >= 14 / Math.max(height - 40, 1);
    return {
      ...baseOption(t),
      grid: { left: 8, right: 8, top: 12, bottom: 4, containLabel: true },
      tooltip: {
        ...(baseOption(t).tooltip as object),
        trigger: "axis",
        axisPointer: { type: "shadow", shadowStyle: { color: t.grid, opacity: 0.5 } },
        formatter: (
          ps: { dataIndex: number; seriesName: string; value: number; color: string }[],
        ) => {
          const i = ps[0]?.dataIndex ?? 0;
          const rows = ps
            .filter((p) => p.value)
            .map((p) => `<div>${dot(p.color)}${esc(p.seriesName)}: ${format(p.value)}</div>`);
          const total = ps.reduce((s, p) => s + (p.value || 0), 0);
          const note = marks
            .filter((m) => m.index === i)
            .map((m) => `<div style="opacity:.8">${esc(m.label)}</div>`);
          return `<div style="font-weight:600">${esc(titles?.[i] ?? labels[i] ?? "")}${series.length > 1 ? `: ${format(total)}` : ""}</div>${rows.join("")}${note.join("")}`;
        },
      },
      xAxis: { type: "category", data: labels, ...axis(t, { splitLine: { show: false } }) },
      yAxis: { type: "value", minInterval: 1, ...axis(t, { axisLine: { show: false } }) },
      series: series.map((s, n) => ({
        type: "bar",
        name: s.label,
        stack: "all",
        data: s.data,
        barMaxWidth: 64,
        cursor: onBarClick ? "pointer" : "default",
        itemStyle: { color: s.color },
        emphasis: { focus: "none" },
        ...(showValues
          ? {
              label: {
                show: true,
                position: "inside",
                color: labelOn(s.color, t),
                fontFamily: t.font,
                fontWeight: 600,
                fontSize: 12,
                formatter: (p: { value: number }) =>
                  p.value && fits(p.value) ? format(p.value) : "",
              },
            }
          : {}),
        ...(n === 0 && marks.length
          ? {
              markLine: {
                symbol: ["none", "none"],
                silent: true,
                animation: false,
                lineStyle: { color: t.muted, type: "dashed", width: 1 },
                label: { show: false },
                data: marks.map((m) => ({ xAxis: m.index })),
              },
            }
          : {}),
      })),
    };
  }, [t, labels, titles, series, marks, onBarClick, format, showValues, height]);
  const click = useCallback(
    (e: ECElementEvent) => {
      const key = series.find((s) => s.label === e.seriesName)?.key;
      if (onBarClick && key && e.componentType === "series") onBarClick(e.dataIndex, key);
    },
    [series, onBarClick],
  );
  return (
    <EChart
      option={option}
      height={height}
      label={label}
      onClick={onBarClick ? click : undefined}
      onPlotClick={onBarClick ? plotClick : undefined}
    />
  );
}

/** Parts of a whole as one bar (projects by state): the parts in order, rounded at the ends. A click gives the
 * part's key. Nothing to show: an empty track. */
export function ShareBar({
  parts,
  label,
  onPartClick,
  height = 14,
}: {
  parts: { key: string; label: string; color: string; value: number }[];
  label: string;
  height?: number;
  onPartClick?: (key: string) => void;
}) {
  const t = useChartTokens();
  const total = parts.reduce((s, p) => s + p.value, 0);
  const option = useMemo(() => {
    const shown = parts.map((p, i) => ({ ...p, i })).filter((p) => p.value > 0);
    const r = height / 2;
    return {
      ...baseOption(t),
      grid: { left: 0, right: 0, top: 0, bottom: 0 },
      tooltip: {
        ...(baseOption(t).tooltip as object),
        trigger: "item",
        formatter: (p: { seriesName: string; value: number; color: string }) =>
          `${dot(p.color)}${esc(p.seriesName)}: ${p.value} of ${total} (${Math.round((100 * p.value) / total)}%)`,
      },
      xAxis: { type: "value", show: false, max: Math.max(total, 1) },
      yAxis: { type: "category", show: false, data: [label] },
      series: total
        ? shown.map((p, n) => ({
            type: "bar",
            name: p.label,
            stack: "all",
            data: [p.value],
            barWidth: height,
            cursor: onPartClick ? "pointer" : "default",
            emphasis: { focus: "none" },
            itemStyle: {
              color: p.color,
              borderRadius: [
                n === 0 ? r : 0,
                n === shown.length - 1 ? r : 0,
                n === shown.length - 1 ? r : 0,
                n === 0 ? r : 0,
              ],
            },
          }))
        : [
            {
              type: "bar",
              data: [1],
              barWidth: height,
              silent: true,
              itemStyle: { color: t.chip, borderRadius: r },
            },
          ],
    };
  }, [t, parts, total, label, height, onPartClick]);
  const click = useCallback(
    (e: ECElementEvent) => {
      const key = parts.find((p) => p.label === e.seriesName)?.key;
      if (onPartClick && key) onPartClick(key);
    },
    [parts, onPartClick],
  );
  return (
    <EChart
      option={option}
      height={height}
      label={label}
      onClick={onPartClick ? click : undefined}
    />
  );
}

/** The indexes of values with no value beside them. */
function lone(data: (number | null)[]): Set<number> {
  const out = new Set<number>();
  data.forEach((v, i) => {
    if (v != null && data[i - 1] == null && data[i + 1] == null) out.add(i);
  });
  return out;
}

/** Lines over days or times, e.g. median and 95th percentile; marks as in TimeBars. Long series (more than 60
 * values) without their dots; empty: what the tooltip says where no line has a value. */
export function Lines({
  labels,
  titles,
  series,
  height = 200,
  marks = [],
  label,
  format = String,
  empty = "No runs",
}: {
  labels: string[];
  titles?: string[];
  series: Series<number | null>[];
  height?: number;
  label: string;
  marks?: { index: number; label: string }[];
  format?: (n: number) => string;
  empty?: string;
}) {
  const t = useChartTokens();
  const option = useMemo(
    () => ({
      ...baseOption(t),
      grid: { left: 8, right: 24, top: 12, bottom: 4, containLabel: true },
      tooltip: {
        ...(baseOption(t).tooltip as object),
        trigger: "axis",
        axisPointer: { type: "line", lineStyle: { color: t.border } },
        formatter: (
          ps: { dataIndex: number; seriesName: string; value: number | null; color: string }[],
        ) => {
          const i = ps[0]?.dataIndex ?? 0;
          const rows = ps
            .filter((p) => p.value != null)
            .map((p) => `<div>${dot(p.color)}${esc(p.seriesName)}: ${format(p.value!)}</div>`);
          const note = marks
            .filter((m) => m.index === i)
            .map((m) => `<div style="opacity:.8">${esc(m.label)}</div>`);
          return `<div style="font-weight:600">${esc(titles?.[i] ?? labels[i] ?? "")}</div>${rows.join("") || `<div>${esc(empty)}</div>`}${note.join("")}`;
        },
      },
      xAxis: {
        type: "category",
        data: labels,
        boundaryGap: false,
        ...axis(t, { splitLine: { show: false } }),
      },
      yAxis: {
        type: "value",
        ...axis(t, { axisLine: { show: false }, axisLabel: { color: t.muted, formatter: format } }),
      },
      series: series.map((s, n) => ({
        type: "line",
        name: s.label,
        data: s.data,
        connectNulls: true,
        symbol: "circle",
        // Long series without dots, but a value with no neighbour would vanish: it keeps its dot.
        ...(s.data.length <= 60
          ? { symbolSize: 7, showSymbol: true }
          : lone(s.data).size
            ? {
                showSymbol: true,
                symbolSize: (_v: unknown, p: { dataIndex: number }) =>
                  lone(s.data).has(p.dataIndex) ? 6 : 0,
              }
            : { symbolSize: 7, showSymbol: false }),
        lineStyle: { color: s.color, width: 2 },
        itemStyle: { color: s.color },
        ...(n === 0 && marks.length
          ? {
              markLine: {
                symbol: ["none", "none"],
                silent: true,
                animation: false,
                label: { show: false },
                lineStyle: { color: t.muted, type: "dashed", width: 1 },
                data: marks.map((m) => ({ xAxis: m.index })),
              },
            }
          : {}),
      })),
    }),
    [t, labels, titles, series, marks, format, empty],
  );
  return <EChart option={option} height={height} label={label} />;
}

/** Horizontal bars, one per category, stacked by series; the categories read top down. */
export function HBars({
  categories,
  series,
  height,
  onBarClick,
  label,
  labelWidth = 160,
  chosen = [],
}: {
  categories: string[];
  series: Series[];
  height?: number;
  label: string;
  /** Pixels for the categories' names; longer ones are cut off. */
  labelWidth?: number;
  onBarClick?: (index: number, series: string) => void;
  /** The bars a filter has chosen (their indexes): the others fade until it's cleared. */
  chosen?: number[];
}) {
  const t = useChartTokens();
  const chosenKey = chosen.join(",");
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  const option = useMemo(() => {
    // Each bar's total at its end, so it reads without the axis.
    const totals = categories.map((_, i) => series.reduce((n, s) => n + (s.data[i] ?? 0), 0));
    const faded = (i: number) => chosen.length > 0 && !chosen.includes(i);
    return {
      ...baseOption(t),
      grid: { left: 8, right: 40, top: 4, bottom: 4, containLabel: true },
      tooltip: {
        ...(baseOption(t).tooltip as object),
        trigger: "axis",
        axisPointer: { type: "shadow", shadowStyle: { color: t.grid, opacity: 0.5 } },
        formatter: (ps: { name: string; seriesName: string; value: number; color: string }[]) =>
          `<div style="font-weight:600">${esc(ps[0]?.name ?? "")}</div>` +
          ps
            .filter((p) => p.value)
            .map((p) => `<div>${dot(p.color)}${esc(p.seriesName)}: ${p.value}</div>`)
            .join(""),
      },
      xAxis: { type: "value", minInterval: 1, ...axis(t, { axisLine: { show: false } }) },
      yAxis: {
        type: "category",
        data: categories,
        inverse: true,
        ...axis(t, {
          splitLine: { show: false },
          axisLabel: { color: t.text, fontFamily: t.font, width: labelWidth, overflow: "truncate" },
        }),
      },
      series: series.map((s, n) => ({
        type: "bar",
        name: s.label,
        stack: "all",
        barMaxWidth: 22,
        cursor: onBarClick ? "pointer" : "default",
        itemStyle: { color: s.color },
        data: s.data.map((value, i) => ({ value, itemStyle: { opacity: faded(i) ? 0.35 : 1 } })),
        ...(n === series.length - 1
          ? {
              label: {
                show: true,
                position: "right",
                color: t.text,
                fontFamily: t.font,
                fontSize: 12,
                formatter: (p: { dataIndex: number }) => String(totals[p.dataIndex] ?? ""),
              },
            }
          : {}),
      })),
    };
  }, [t, categories, series, onBarClick, chosenKey]);
  const click = useCallback(
    (e: ECElementEvent) => {
      const key = series.find((s) => s.label === e.seriesName)?.key;
      if (onBarClick && key) onBarClick(e.dataIndex, key);
    },
    [series, onBarClick],
  );
  return (
    <EChart
      option={option}
      height={height ?? Math.max(120, categories.length * 34 + 24)}
      label={label}
      onClick={onBarClick ? click : undefined}
    />
  );
}

/** A ring of parts with the total in its middle and the legend beside it. */
export function Donut({
  parts,
  title,
  subtitle,
  onClick,
  label,
  size = 180,
}: {
  parts: { key: string; label: string; color: string; value: number }[];
  title: string;
  subtitle: string;
  onClick?: (key: string) => void;
  label: string;
  size?: number;
}) {
  const t = useChartTokens();
  const shown = parts.filter((p) => p.value > 0);
  const option = useMemo(
    () => ({
      ...baseOption(t),
      tooltip: {
        ...(baseOption(t).tooltip as object),
        trigger: "item",
        formatter: (p: { name: string; value: number; color: string }) =>
          `${dot(p.color)}${esc(p.name)}: ${p.value}`,
      },
      series: [
        {
          type: "pie",
          radius: ["62%", "88%"],
          avoidLabelOverlap: false,
          label: { show: false },
          labelLine: { show: false },
          cursor: onClick ? "pointer" : "default",
          itemStyle: { borderColor: t.surface, borderWidth: 2 },
          emphasis: { scale: true, scaleSize: 4 },
          data: shown.map((p) => ({
            name: p.label,
            value: p.value,
            itemStyle: { color: p.color },
          })),
        },
      ],
    }),
    [t, shown, onClick],
  );
  const click = useCallback(
    (e: ECElementEvent) => {
      const key = shown.find((p) => p.label === e.name)?.key;
      if (onClick && key) onClick(key);
    },
    [shown, onClick],
  );
  return (
    <div className="glodrik-donut">
      <div className="glodrik-donut-ring" style={{ width: size, height: size }}>
        <EChart option={option} height={size} label={label} onClick={onClick ? click : undefined} />
        <div className="glodrik-donut-center" aria-hidden>
          <strong>{title}</strong>
          <span>{subtitle}</span>
        </div>
      </div>
      <Legend
        items={shown.map((p) => ({ key: p.key, label: p.label, color: p.color, value: p.value }))}
      />
    </div>
  );
}

/** Rows by columns, stronger for more (e.g. weekdays by hours), with the scale beside it. */
export function Heatmap({
  rows,
  columns,
  values,
  height,
  label,
  cellTitle,
}: {
  rows: string[];
  columns: string[];
  values: number[][];
  height?: number;
  label: string;
  cellTitle: (row: number, column: number, value: number) => string;
}) {
  const t = useChartTokens();
  const max = Math.max(1, ...values.flat());
  const option = useMemo(
    () => ({
      ...baseOption(t),
      grid: { left: 4, right: 4, top: 4, bottom: 4, containLabel: true },
      tooltip: {
        ...(baseOption(t).tooltip as object),
        trigger: "item",
        formatter: (p: { value: [number, number, number] }) =>
          esc(cellTitle(p.value[1], p.value[0], p.value[2])),
      },
      xAxis: {
        type: "category",
        data: columns,
        ...axis(t, {
          axisLine: { show: false },
          splitLine: { show: false },
          axisLabel: { color: t.muted, interval: (i: number) => i % 4 === 0 },
        }),
      },
      yAxis: {
        type: "category",
        data: rows,
        inverse: true,
        ...axis(t, {
          axisLine: { show: false },
          splitLine: { show: false },
          axisLabel: { color: t.muted, interval: 0 },
        }),
      },
      // Empty cells in the chip colour, the others in accent, more opaque for more.
      // Empty cells in the chip colour; the others in the heatmap colour, in four steps up to the most.
      visualMap: {
        show: false,
        type: "piecewise",
        dimension: 2,
        pieces: [
          { value: 0, color: t.chip },
          ...[0.35, 0.55, 0.78, 1].map((a, i) => ({
            gt: (max * i) / 4,
            lte: (max * (i + 1)) / 4,
            color: withAlpha(t.heatmap, a),
          })),
        ],
      },
      series: [
        {
          type: "heatmap",
          data: values.flatMap((r, y) => r.map((v, x) => [x, y, v])),
          itemStyle: { borderColor: t.surface, borderWidth: 2, borderRadius: 2 },
          emphasis: { itemStyle: { borderColor: t.text } },
        },
      ],
    }),
    [t, rows, columns, values, max, cellTitle],
  );
  const [width, setWidth] = useState(0);
  const measure = useCallback((el: HTMLDivElement | null) => {
    if (!el) return;
    const ro = new ResizeObserver(() => setWidth(el.clientWidth));
    ro.observe(el);
  }, []);
  // Square cells: the plot's width shares out over the columns; rows at least as high as their labels.
  const auto = width
    ? Math.round(Math.max(16, (width - 40) / columns.length) * rows.length + 28)
    : 160;
  return (
    <div className="glodrik-heatmap-kit">
      <div ref={measure}>
        <EChart option={option} height={height ?? auto} label={label} />
      </div>
      <div className="glodrik-heatmap-scale" aria-hidden>
        <span>High</span>
        <span
          className="glodrik-heatmap-ramp"
          style={{ background: `linear-gradient(${t.heatmap}, ${t.chip})` }}
        />
        <span>Low</span>
      </div>
    </div>
  );
}

/** A small trend line without axes, missing values as zero. */
export function Sparkline({
  values,
  width = 120,
  height = 32,
}: {
  values: number[];
  width?: number;
  height?: number;
}) {
  const t = useChartTokens();
  const option = useMemo(
    () => ({
      animation: false,
      grid: { left: 1, right: 1, top: 3, bottom: 3 },
      xAxis: { type: "category", show: false, data: values.map((_, i) => i), boundaryGap: false },
      yAxis: { type: "value", show: false, min: 0 },
      series: [
        {
          type: "line",
          data: values,
          symbol: "none",
          silent: true,
          lineStyle: { color: t.trend, width: 1.5 },
        },
      ],
    }),
    [t, values],
  );
  if (values.length < 2 || values.every((v) => v === 0)) return null;
  return (
    <div className="glodrik-sparkline" style={{ width, height }}>
      <EChart option={option} height={height} label="Trend" />
    </div>
  );
}

/** Job and result statuses in their colours, for every chart that shows them. */
export function statusColors(t: ChartTokens): Record<string, string> {
  return {
    ...t.result,
    successful: t.success,
    failed: t.danger,
    error: t.error,
    canceled: t.neutral,
  };
}

/** WCAG's relative luminance of a #rrggbb colour (null for anything else). */
function luminance(hex: string): number | null {
  const m = /^#([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return null;
  const [r, g, b] = [0, 2, 4].map((i) => {
    const c = parseInt(m[1]!.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
}

/** The value label colour for a bar: the theme's light or dark label, whichever contrasts more with it. */
export function labelOn(fill: string, t: ChartTokens): string {
  const [f, light, dark] = [luminance(fill), luminance(t.labelLight), luminance(t.labelDark)];
  if (f === null || light === null || dark === null) return t.labelLight;
  const ratio = (a: number, b: number) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
  return ratio(f, light) >= ratio(f, dark) ? t.labelLight : t.labelDark;
}

/** Colours for categories without a meaning of their own, in this order. */
export const categorical = (t: ChartTokens) => [
  t.accent,
  t.blue,
  t.neutral,
  t.teal,
  t.success,
  t.warning,
];
