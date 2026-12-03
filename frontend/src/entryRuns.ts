// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The jobs a host or a group of an inventory took part in, as one shape for their pages' charts, Jobs and
// Statistics tabs (pages/EntryTabs.tsx): a host's from GET /inventories/{id}/hosts/{id}/jobs (its task results),
// a group's from GET /inventories/{id}/groups/{id}/jobs (its hosts by their worst result).
import type { Counts, Group, GroupJob, Host, HostJob, Job } from "./api";
import { type Day, dayList, isoDate } from "./components/ActivityCharts";

export type HostOutcome = "failed" | "unreachable" | "changed" | "ok";
/** Bottom to top in the bars, and the legends' order. */
export const OUTCOMES: HostOutcome[] = ["ok", "changed", "unreachable", "failed"];
/** A host's worst result in a job, as the hosts list's Last result. */
export const outcomeOf = (c: Pick<Counts, "failed" | "unreachable" | "changed">): HostOutcome =>
  c.failed ? "failed" : c.unreachable ? "unreachable" : c.changed ? "changed" : "ok";

/** A host or a group, and where its jobs are. */
export type Entry =
  | { kind: "host"; inventory: string; host: Host }
  | { kind: "group"; inventory: string; group: Group };
export const entryName = (e: Entry) => (e.kind === "host" ? e.host.name : e.group.name);
export const entryId = (e: Entry) => (e.kind === "host" ? e.host.id : e.group.id);
/** "this host", "this group": the charts' and lists' words. */
export const entryNoun = (e: Entry) => `this ${e.kind}`;

export interface Run {
  job: Job;
  /** The host's worst result; a group's: the worst of its hosts'. */
  outcome: HostOutcome;
  /** How long the host took; a group's: its slowest host. */
  duration: number | null;
  /** A host's task results. */
  tasks?: Counts;
  /** A group's hosts by their worst result. */
  hosts?: Record<HostOutcome, number>;
}

export const fromHostJob = (r: HostJob): Run => ({
  job: r.job,
  outcome: outcomeOf(r),
  duration: r.duration,
  tasks: r,
});
export const fromGroupJob = (r: GroupJob): Run => ({
  job: r.job,
  outcome: outcomeOf(r),
  duration: r.duration,
  hosts: { ok: r.ok, changed: r.changed, unreachable: r.unreachable, failed: r.failed },
});

export function runsPath(e: Entry, period?: { start: number; end: number }, limit = 1000): string {
  const q = new URLSearchParams({ limit: String(limit) });
  if (period) {
    q.set("start", new Date(period.start).toISOString());
    q.set("end", new Date(period.end).toISOString());
  }
  return `/inventories/${e.inventory}/${e.kind === "host" ? "hosts" : "groups"}/${entryId(e)}/jobs?${q}`;
}

export const failing = (r: Run) => r.outcome === "failed" || r.outcome === "unreachable";

/** The value below which a share q of the sorted values lies (nearest rank). */
export const quantile = (sorted: number[], q: number) =>
  sorted.length ? sorted[Math.max(0, Math.ceil(q * sorted.length) - 1)]! : null;

/** Per local day: its jobs by outcome, and how long they took (typical, 95%). */
export type RunDay = Day & Record<HostOutcome, number>;
export function runDays(rows: Run[], start: number, end: number): RunDay[] {
  const byDay = new Map<string, Run[]>();
  for (const r of rows) {
    const k = isoDate(new Date(r.job.created_at));
    byDay.set(k, [...(byDay.get(k) ?? []), r]);
  }
  return dayList(undefined, start, end).map((d) => {
    const of = byDay.get(d.key) ?? [];
    const durations = of
      .flatMap((r) => (r.duration === null ? [] : [r.duration]))
      .sort((a, b) => a - b);
    const count = (o: HostOutcome) => of.filter((r) => r.outcome === o).length;
    return {
      ...d,
      runs: of.length,
      successful: of.filter((r) => !failing(r)).length,
      failed: count("failed"),
      unreachable: count("unreachable"),
      changed: count("changed"),
      ok: count("ok"),
      median: quantile(durations, 0.5),
      p95: quantile(durations, 0.95),
    };
  });
}

/** A period's figures: its jobs, the share without failures, the typical duration, the jobs with changes. */
export function runFigures(rows: Run[]) {
  const durations = rows
    .flatMap((r) => (r.duration === null ? [] : [r.duration]))
    .sort((a, b) => a - b);
  return {
    runs: rows.length,
    clean: rows.length ? (100 * rows.filter((r) => !failing(r)).length) / rows.length : null,
    median: quantile(durations, 0.5),
    changed: rows.filter((r) => (r.tasks ? r.tasks.changed > 0 : (r.hosts?.changed ?? 0) > 0))
      .length,
  };
}

/** Its templates with the most jobs, by outcome (the 8 with the most). */
export function byTemplate(
  rows: Run[],
  top = 8,
): { id: string | null; name: string; runs: Run[] }[] {
  const by = new Map<string, { id: string | null; name: string; runs: Run[] }>();
  for (const r of rows) {
    const k = r.job.template_id ?? r.job.template_name;
    const e = by.get(k) ?? { id: r.job.template_id, name: r.job.template_name, runs: [] };
    e.runs.push(r);
    by.set(k, e);
  }
  return [...by.values()]
    .sort((a, b) => b.runs.length - a.runs.length || a.name.localeCompare(b.name))
    .slice(0, top);
}
