// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The topology's performance graphs (components/PerformanceCharts.tsx, docs: design/observability.md, "In the UI"):
 * which figures of the metrics store each component's graphs show, and the store's series as chart lines. */

export type PerfKind = "api" | "worker" | "postgresql" | "valkey";
export type PerfPeriod = "1h" | "24h" | "7d" | "90d";
export const PERIODS: { key: PerfPeriod; label: string }[] = [
  { key: "1h", label: "Hour" }, { key: "24h", label: "Day" }, { key: "7d", label: "Week" }, { key: "90d", label: "90 days" },
];

/** A figure's series as GET /api/metrics returns them: [time, average, minimum, maximum]. */
export interface MetricSeries {
  name: string; labels: Record<string, string>; unit: string; resolution: string;
  points: [string, number, number, number][];
}

/** How a graph's values read. */
export type PerfFormat = "percent" | "bytes" | "rate" | "count" | "seconds";
/** A line: the figure (its names, old and new OpenTelemetry names alike), the labels it must have, and its name; or
 * one line per value of a label (by), leaving out some values. Tone: a chart token. */
export interface PerfLine {
  names: string[]; match?: Record<string, string>; label?: string; by?: string; except?: string[];
  tone?: "danger" | "neutral";
}
export interface PerfGraph { title: string; format: PerfFormat; lines: PerfLine[] }

const HTTP_RATE = ["http.server.request.duration.rate", "http.server.duration.rate"];
const HTTP_P = (q: string) => [`http.server.request.duration.${q}`, `http.server.duration.${q}`];

export const GRAPHS: Record<PerfKind, PerfGraph[]> = {
  api: [
    { title: "Requests", format: "rate", lines: [
      { names: HTTP_RATE, match: { outcome: "ok" }, label: "Answered" },
      { names: HTTP_RATE, match: { outcome: "error" }, label: "Server errors", tone: "danger" }] },
    { title: "Response time", format: "seconds", lines: [
      { names: HTTP_P("p50"), match: { outcome: "ok" }, label: "Median" },
      { names: HTTP_P("p95"), match: { outcome: "ok" }, label: "95th percentile" }] },
    { title: "CPU", format: "percent", lines: [{ names: ["process.cpu.utilization"], label: "Process" }] },
    { title: "Memory", format: "bytes", lines: [{ names: ["process.memory.usage"], label: "Process" }] },
    { title: "Database connections", format: "count", lines: [{ names: ["glodrik.db.connections"], by: "state" }] },
    { title: "Job events stored", format: "rate", lines: [{ names: ["glodrik.events.stored"], label: "Events" }] },
  ],
  worker: [
    { title: "Running jobs", format: "count", lines: [{ names: ["glodrik.worker.jobs.running"], label: "Jobs" }] },
    { title: "CPU", format: "percent", lines: [{ names: ["system.cpu.utilization"], by: "state", except: ["idle"] }] },
    { title: "Memory", format: "percent", lines: [{ names: ["system.memory.utilization"], by: "state", except: ["free"] }] },
    { title: "Project cache disk", format: "percent", lines: [{ names: ["glodrik.worker.disk.utilization"], label: "Used" }] },
    { title: "Image pulls", format: "rate", lines: [{ names: ["glodrik.worker.image.pulls"], by: "result" }] },
    { title: "Worker process memory", format: "bytes", lines: [{ names: ["process.memory.usage"], label: "Process" }] },
  ],
  postgresql: [
    { title: "Connections", format: "count", lines: [{ names: ["postgresql.connections"], label: "Connections" }] },
    { title: "Transactions", format: "rate", lines: [{ names: ["postgresql.transactions"], label: "Transactions" }] },
    { title: "Cache hits", format: "percent", lines: [{ names: ["postgresql.cache_hit_ratio"], label: "Read from memory" }] },
    { title: "Database size", format: "bytes", lines: [{ names: ["postgresql.size"], label: "Size" }] },
  ],
  valkey: [
    { title: "Memory", format: "bytes", lines: [{ names: ["valkey.memory.used"], label: "Used" }] },
    { title: "Operations", format: "rate", lines: [{ names: ["valkey.operations"], label: "Operations" }] },
    { title: "Clients", format: "count", lines: [{ names: ["valkey.clients"], label: "Clients" }] },
    { title: "Entries waiting", format: "count", lines: [{ names: ["glodrik.stream.waiting"], by: "stream" }] },
  ],
};

/** Every figure the kind's graphs read, for one request. */
export function namesOf(kind: PerfKind): string[] {
  return [...new Set(GRAPHS[kind].flatMap((g) => g.lines.flatMap((l) => l.names)))];
}

/** A value in the graph's unit: milliseconds as seconds, so old and new HTTP figures read alike. */
const scaled = (s: MetricSeries, v: number) => (s.unit === "ms" ? v / 1000 : v);

/** The graph's lines over the times any of them has: {times, lines: [{label, tone, data (null where none)}]}. */
export function shape(graph: PerfGraph, series: MetricSeries[]) {
  const lines: { label: string; tone?: string; values: Map<string, number> }[] = [];
  for (const line of graph.lines) {
    const own = series.filter((s) => line.names.includes(s.name)
      && Object.entries(line.match ?? {}).every(([k, v]) => s.labels[k] === v));
    if (line.by) {
      const groups = new Map<string, Map<string, number>>();
      for (const s of own) {
        const value = s.labels[line.by] ?? "";
        if (line.except?.includes(value)) continue;
        const m = groups.get(value) ?? new Map<string, number>();
        for (const [at, avg] of s.points) m.set(at, (m.get(at) ?? 0) + scaled(s, avg));
        groups.set(value, m);
      }
      for (const [value, m] of [...groups].sort(([a], [b]) => a.localeCompare(b))) {
        lines.push({ label: value || "–", tone: line.tone, values: m });
      }
    } else {
      const m = new Map<string, number>();
      for (const s of own) for (const [at, avg] of s.points) m.set(at, (m.get(at) ?? 0) + scaled(s, avg));
      lines.push({ label: line.label ?? line.names[0], tone: line.tone, values: m });
    }
  }
  const times = [...new Set(lines.flatMap((l) => [...l.values.keys()]))].sort();
  return {
    times,
    lines: lines.map((l) => ({ label: l.label, tone: l.tone, data: times.map((t) => l.values.get(t) ?? null) })),
  };
}

export function formatValue(format: PerfFormat, v: number): string {
  if (format === "percent") return `${(v * 100).toFixed(v < 0.1 ? 1 : 0)} %`;
  if (format === "bytes") {
    const units = ["B", "kB", "MB", "GB", "TB"];
    let n = v, i = 0;
    while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
    return `${n.toFixed(n < 10 && i > 0 ? 1 : 0)} ${units[i]}`;
  }
  if (format === "rate") return `${v < 10 ? v.toFixed(v < 1 ? 2 : 1) : Math.round(v)}/s`;
  if (format === "seconds") return v < 1 ? `${Math.round(v * 1000)} ms` : `${v.toFixed(1)} s`;
  return Number.isInteger(v) ? String(v) : v.toFixed(1);
}
