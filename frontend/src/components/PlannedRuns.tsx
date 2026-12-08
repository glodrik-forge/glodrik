// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The planned runs of a schedules list's enabled schedules over the next seven days (docs: design/schedules.md),
 * above the list as a chart is: each day its times and schedules, a busy day the first few and a count (all of them
 * on hover). A day narrows the list to the schedules that run on it; choosing it again shows them all. */

import { Tooltip } from "@patternfly/react-core";
import { useMemo } from "react";
import { api, type Schedule, type ScheduleTarget } from "../api";
import { ChartCard } from "../charts";
import { useLoad } from "./useLoad";
import "./planned-runs.css";
import { formatClock, formatDate } from "./format";

export type PlannedRuns = { schedule_id: string; runs: string[]; more: boolean };
type Run = { at: number; schedule: Schedule };

const DAYS = 7;
/** Runs a day shows before its count. */
const SHOWN = 3;
/** Runs the count's tooltip lists. */
const LISTED = 20;

/** Midnight of the day `offset` days from today, in the browser's time zone. */
export function dayStart(offset: number, now = Date.now()): number {
  const d = new Date(now);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + offset).getTime();
}

const time = (at: number) => formatClock(at);
const TONES: Record<ScheduleTarget, string> = {
  template: "automation",
  project: "automation",
  inventory_source: "infra",
  remote_source: "library",
};

/** The days' planned runs: loaded for the list's scope (query, as GET /schedules takes it). */
export function usePlannedRuns(query: string, reload: unknown) {
  const start = dayStart(0);
  const range = `start=${new Date(start).toISOString()}&end=${new Date(dayStart(DAYS)).toISOString()}`;
  return useLoad(
    (s) => api.get<PlannedRuns[]>(`/schedules/planned?${query}&${range}`, s),
    [query, range, reload],
  );
}

/** The ids of the schedules that run on the day starting at `day`. */
export function runningOn(planned: PlannedRuns[] | undefined, day: number): Set<string> {
  const d = new Date(day);
  const end = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1).getTime();
  return new Set(
    (planned ?? [])
      .filter((p) =>
        p.runs.some((r) => {
          const t = Date.parse(r);
          return t >= day && t < end;
        }),
      )
      .map((p) => p.schedule_id),
  );
}

export function PlannedRunsCard({
  planned,
  schedules,
  chosen,
  onDay,
}: {
  planned: PlannedRuns[] | undefined;
  schedules: Schedule[];
  chosen: number | null;
  onDay: (day: number | null) => void;
}) {
  const days = useMemo(() => {
    const byId = new Map(schedules.map((x) => [x.id, x]));
    const runs: Run[] = (planned ?? [])
      .flatMap((p) => {
        const schedule = byId.get(p.schedule_id);
        return schedule ? p.runs.map((r) => ({ at: Date.parse(r), schedule })) : [];
      })
      .sort((a, b) => a.at - b.at || a.schedule.name.localeCompare(b.schedule.name));
    return Array.from({ length: DAYS }, (_, i) => {
      const start = dayStart(i);
      const end = dayStart(i + 1);
      const more = (planned ?? []).some((p) => p.more && byId.has(p.schedule_id));
      return { start, runs: runs.filter((r) => r.at >= start && r.at < end), more };
    });
  }, [planned, schedules]);
  const total = days.reduce((n, d) => n + d.runs.length, 0);

  return (
    <ChartCard
      className="glodrik-planned-card"
      title="Planned runs"
      subtitle={planned ? `Next ${DAYS} days · ${total} run${total === 1 ? "" : "s"}` : "Loading…"}
    >
      <div
        className="glodrik-planned"
        role="group"
        aria-label="Planned runs per day; select a day to narrow the list"
      >
        {days.map((d, i) => {
          const date = new Date(d.start);
          const label =
            i === 0
              ? `Today ${formatDate(date, { year: false })}`
              : formatDate(date, { weekday: true, year: false });
          const extra = d.runs.length - SHOWN;
          return (
            <button
              key={d.start}
              type="button"
              className="glodrik-planned-day"
              aria-pressed={chosen === d.start}
              aria-label={`${label}: ${d.runs.length} planned run${d.runs.length === 1 ? "" : "s"}`}
              onClick={() => onDay(chosen === d.start ? null : d.start)}
            >
              <span className="glodrik-planned-date">{label}</span>
              {d.runs.length === 0 && <span className="glodrik-muted">–</span>}
              {d.runs.slice(0, extra > 0 ? SHOWN - 1 : SHOWN).map((r) => (
                <span
                  key={`${r.schedule.id}-${r.at}`}
                  className="glodrik-planned-run"
                  title={r.schedule.name}
                >
                  <span
                    className={`glodrik-planned-dot glodrik-planned-${TONES[r.schedule.target_type]}`}
                    aria-hidden
                  />
                  <span>{time(r.at)}</span>
                  <span className="glodrik-muted glodrik-ellipsis">{r.schedule.name}</span>
                </span>
              ))}
              {extra > 0 && (
                <Tooltip
                  content={
                    <div>
                      {d.runs.slice(0, LISTED).map((r) => (
                        <div key={`${r.schedule.id}-${r.at}`}>
                          {time(r.at)} {r.schedule.name}
                        </div>
                      ))}
                      {(d.runs.length > LISTED || d.more) && <div>…</div>}
                    </div>
                  }
                >
                  <span className="glodrik-planned-more">+{extra + 1} more</span>
                </Tooltip>
              )}
            </button>
          );
        })}
      </div>
    </ChartCard>
  );
}
