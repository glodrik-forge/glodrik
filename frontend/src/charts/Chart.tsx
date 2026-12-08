// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The chart kit's base (docs: design/jobs-and-insights.md, "Charts: Glodrik's own"): Apache ECharts, module by
// module and loaded on demand (echarts.ts), drawn on canvas with a theme from theme.css, so dark and light
// follow the app. Legends are Glodrik's own HTML (Legend.tsx), the same beside every chart; tooltips look like
// PatternFly's.

import type { ECElementEvent, ECharts, EChartsCoreOption } from "echarts/core";
import {
  createContext,
  createElement,
  type ReactNode,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useTheme } from "../theme";

export type { ECElementEvent };

/** The colours charts use, read from theme.css for the current theme. */
export interface ChartTokens {
  text: string;
  muted: string;
  border: string;
  grid: string;
  surface: string;
  accent: string;
  median: string;
  trend: string;
  heatmap: string;
  progress: string;
  blue: string;
  admin: string;
  library: string;
  success: string;
  danger: string;
  error: string;
  warning: string;
  neutral: string;
  teal: string;
  darkDanger: string;
  chip: string;
  tooltipBg: string;
  tooltipText: string;
  font: string;
  /** One per use (theme.css), most sharing a base colour above. */
  local: string;
  p95: string;
  /** The infrastructure pages' median, trend and heatmap colour and their 95th percentile (ChartTone). */
  infra: string;
  infraP95: string;
  result: Record<"ok" | "changed" | "failed" | "unreachable" | "skipped" | "ignored", string>;
  audit: Record<"configuration" | "access" | "authentication" | "runs", string>;
  /** Values inside bars: whichever has more contrast on the bar (labelOn). */
  labelLight: string;
  labelDark: string;
}

function read(): ChartTokens {
  const css = getComputedStyle(document.documentElement);
  const v = (name: string, fallback = "") => css.getPropertyValue(name).trim() || fallback;
  return {
    text: v("--glodrik-text"),
    muted: v("--glodrik-muted"),
    border: v("--glodrik-border"),
    grid: v("--glodrik-chart-grid"),
    surface: v("--glodrik-surface"),
    accent: v("--glodrik-accent"),
    progress: v("--glodrik-progress"),
    blue: v("--glodrik-kind-automation"),
    admin: v("--glodrik-kind-admin"),
    library: v("--glodrik-kind-library"),
    success: v("--glodrik-chart-success"),
    danger: v("--glodrik-chart-failure"),
    error: v("--glodrik-chart-error"),
    warning: v("--glodrik-warning"),
    neutral: v("--glodrik-chart-neutral"),
    median: v("--glodrik-chart-median"),
    trend: v("--glodrik-chart-trend"),
    heatmap: v("--glodrik-chart-heatmap"),
    teal: v("--glodrik-chart-teal"),
    darkDanger: v("--glodrik-chart-dark-danger"),
    chip: v("--glodrik-chip"),
    tooltipBg: v("--pf-t--global--background--color--inverse--default", "#151515"),
    tooltipText: v("--pf-t--global--text--color--inverse", "#ffffff"),
    font: v("--pf-t--global--font--family--body", "sans-serif"),
    local: v("--glodrik-chart-local"),
    p95: v("--glodrik-chart-p95"),
    infra: v("--glodrik-chart-infra"),
    infraP95: v("--glodrik-chart-infra-p95"),
    result: {
      ok: v("--glodrik-result-ok"),
      changed: v("--glodrik-result-changed"),
      failed: v("--glodrik-result-failed"),
      unreachable: v("--glodrik-result-unreachable"),
      skipped: v("--glodrik-result-skipped"),
      ignored: v("--glodrik-result-ignored"),
    },
    audit: {
      configuration: v("--glodrik-audit-configuration"),
      access: v("--glodrik-audit-access"),
      authentication: v("--glodrik-audit-authentication"),
      runs: v("--glodrik-audit-runs"),
    },
    labelLight: v("--glodrik-chart-label-light", "#ffffff"),
    labelDark: v("--glodrik-chart-label-dark", "#14171a"),
  };
}

/** Whose charts these are: an automation page's (projects, templates, jobs) or an infrastructure page's
 * (inventories, hosts, credentials, environments, notifiers), in the sidebar's colours. */
export type Tone = "automation" | "infra";
const ToneContext = createContext<Tone>("automation");

/** The charts inside take the tone's colours for the median, trend and heatmap (theme.css). */
export function ChartTone({ tone, children }: { tone: Tone; children: ReactNode }) {
  return createElement(ToneContext.Provider, { value: tone }, children);
}

/** The tokens, read again when the theme changes, in the surrounding ChartTone's colours. */
export function useChartTokens(): ChartTokens {
  const { theme } = useTheme();
  const tone = useContext(ToneContext);
  const [tokens, setTokens] = useState(read);
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  useEffect(() => {
    // Read after the theme provider has applied the new CSS variables to <html>.
    const frame = requestAnimationFrame(() => setTokens(read()));
    return () => cancelAnimationFrame(frame);
  }, [theme]);
  return useMemo(
    () =>
      tone === "infra"
        ? {
            ...tokens,
            median: tokens.infra,
            trend: tokens.infra,
            heatmap: tokens.infra,
            p95: tokens.infraP95,
          }
        : tokens,
    [tokens, tone],
  );
}

/** What every chart shares: the font, axis colours and a tooltip like PatternFly's. */
export function baseOption(t: ChartTokens): EChartsCoreOption {
  return {
    animationDuration: 300,
    textStyle: { fontFamily: t.font, color: t.muted, fontSize: 12 },
    tooltip: {
      backgroundColor: t.tooltipBg,
      borderWidth: 0,
      padding: [6, 10],
      textStyle: { color: t.tooltipText, fontFamily: t.font, fontSize: 14 },
      extraCssText: "border-radius: 4px; box-shadow: 0 4px 12px rgb(0 0 0 / 0.3);",
    },
  };
}

/** An axis in Glodrik's colours. */
export function axis(t: ChartTokens, extra: Record<string, unknown> = {}) {
  return {
    axisLine: { lineStyle: { color: t.border } },
    axisTick: { show: false },
    axisLabel: { color: t.muted, fontFamily: t.font, fontSize: 12 },
    splitLine: { lineStyle: { color: t.grid } },
    ...extra,
  };
}

/** One ECharts instance in a div; option replaces the last one; resizes with its box. */
export function EChart({
  option,
  height,
  label,
  onClick,
  onPlotClick,
  className,
}: {
  option: EChartsCoreOption;
  height: number | string;
  label: string;
  onClick?: (e: ECElementEvent) => void;
  className?: string;
  /** A click anywhere but on a drawn element, at its pixel; for charts whose columns open like their bars. */
  onPlotClick?: (pixel: [number, number], chart: ECharts) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [chart, setChart] = useState<ECharts | null>(null);
  useEffect(() => {
    let c: ECharts | null = null,
      ro: ResizeObserver | null = null,
      gone = false;
    void import("./echarts").then(({ default: echarts }) => {
      if (gone) return;
      c = echarts.init(box.current!, undefined, { renderer: "canvas" });
      ro = new ResizeObserver(() => c?.resize());
      ro.observe(box.current!);
      setChart(c);
    });
    return () => {
      gone = true;
      ro?.disconnect();
      c?.dispose();
    };
  }, []);
  useEffect(() => {
    chart?.setOption(option, { notMerge: true });
  }, [chart, option]);
  useEffect(() => {
    if (!chart || !onClick) return;
    chart.on("click", onClick);
    return () => {
      chart.off("click", onClick);
    };
  }, [chart, onClick]);
  useEffect(() => {
    if (!chart || !onPlotClick) return;
    const zr = chart.getZr();
    const handler = (e: { target?: unknown; offsetX: number; offsetY: number }) => {
      if (!e.target) onPlotClick([e.offsetX, e.offsetY], chart);
    };
    zr.on("click", handler);
    return () => {
      zr.off("click", handler);
    };
  }, [chart, onPlotClick]);
  return (
    <div
      ref={box}
      role="img"
      aria-label={label}
      className={className}
      style={{ width: "100%", height }}
    />
  );
}
