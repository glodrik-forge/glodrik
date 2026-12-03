// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { GroupJob, HostJob } from "./api";
import {
  byTemplate,
  fromGroupJob,
  fromHostJob,
  outcomeOf,
  runDays,
  runFigures,
  runsPath,
} from "./entryRuns";

const job = (at: Date, template = "deploy") =>
  ({
    created_at: at.toISOString(),
    template_id: template,
    template_name: template,
  }) as HostJob["job"];
const hostRun = (at: Date, c: Partial<HostJob>, duration: number, template?: string) =>
  fromHostJob({
    host: "web1",
    ok: 0,
    changed: 0,
    failed: 0,
    ignored: 0,
    unreachable: 0,
    skipped: 0,
    rescued: 0,
    started_at: null,
    finished_at: null,
    duration,
    ...c,
    job: job(at, template),
  });

describe("a host's or group's runs", () => {
  it("takes the worst result in a job", () => {
    expect(outcomeOf({ changed: 1, failed: 1, unreachable: 1 })).toBe("failed");
    expect(outcomeOf({ changed: 1, failed: 0, unreachable: 1 })).toBe("unreachable");
    expect(outcomeOf({ changed: 1, failed: 0, unreachable: 0 })).toBe("changed");
    expect(outcomeOf({ changed: 0, failed: 0, unreachable: 0 })).toBe("ok");
  });

  it("reads a group's jobs: its hosts by their worst result", () => {
    const g: GroupJob = {
      job: job(new Date()),
      hosts: 3,
      failed: 0,
      unreachable: 1,
      changed: 1,
      ok: 1,
      duration: 9,
    };
    const r = fromGroupJob(g);
    expect(r.outcome).toBe("unreachable");
    expect(r.hosts).toEqual({ ok: 1, changed: 1, unreachable: 1, failed: 0 });
  });

  it("counts jobs per local day, with typical durations", () => {
    const start = new Date(2026, 11, 1).getTime(),
      end = new Date(2026, 11, 3).getTime();
    const days = runDays(
      [
        hostRun(new Date(2026, 11, 1, 9), { ok: 2 }, 10),
        hostRun(new Date(2026, 11, 1, 18), { ok: 2, changed: 1 }, 30),
        hostRun(new Date(2026, 11, 2, 8), { failed: 1 }, 5),
      ],
      start,
      end,
    );
    expect(days.map((d) => [d.runs, d.ok, d.changed, d.failed, d.successful])).toEqual([
      [2, 1, 1, 0, 2],
      [1, 0, 0, 1, 0],
    ]);
    expect(days.map((d) => [d.median, d.p95])).toEqual([
      [10, 30],
      [5, 5],
    ]);
  });

  it("sums a period's figures and its templates", () => {
    const rows = [
      hostRun(new Date(), { changed: 1 }, 4, "a"),
      hostRun(new Date(), { failed: 1 }, 8, "b"),
      hostRun(new Date(), {}, 6, "a"),
    ];
    expect(runFigures(rows)).toEqual({ runs: 3, clean: (100 * 2) / 3, median: 6, changed: 1 });
    expect(byTemplate(rows).map((x) => [x.name, x.runs.length])).toEqual([
      ["a", 2],
      ["b", 1],
    ]);
  });

  it("asks a host's or a group's endpoint", () => {
    const host = { id: "h1" } as never,
      group = { id: "g1" } as never;
    expect(runsPath({ kind: "host", inventory: "i", host }, undefined, 100)).toBe(
      "/inventories/i/hosts/h1/jobs?limit=100",
    );
    expect(runsPath({ kind: "group", inventory: "i", group }, { start: 0, end: 1000 })).toBe(
      `/inventories/i/groups/g1/jobs?limit=1000&start=${encodeURIComponent("1970-01-01T00:00:00.000Z")}&end=${encodeURIComponent("1970-01-01T00:00:01.000Z")}`,
    );
  });
});
