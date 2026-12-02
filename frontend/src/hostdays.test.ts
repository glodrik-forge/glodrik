// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { HostJob } from "./api";
import { hostDays, outcomeOf } from "./pages/HostTabs";

const run = (at: Date, c: Partial<HostJob>, duration: number): HostJob => ({
  host: "web1", ok: 0, changed: 0, failed: 0, ignored: 0, unreachable: 0, skipped: 0, rescued: 0,
  started_at: null, finished_at: null, duration, ...c, job: { created_at: at.toISOString() } as HostJob["job"],
});

describe("host figures", () => {
  it("takes its worst result in a job", () => {
    expect(outcomeOf({ ok: 3, changed: 1, failed: 1, ignored: 0, unreachable: 1, skipped: 0 })).toBe("failed");
    expect(outcomeOf({ ok: 3, changed: 1, failed: 0, ignored: 0, unreachable: 1, skipped: 0 })).toBe("unreachable");
    expect(outcomeOf({ ok: 3, changed: 1, failed: 0, ignored: 0, unreachable: 0, skipped: 0 })).toBe("changed");
    expect(outcomeOf({ ok: 3, changed: 0, failed: 0, ignored: 1, unreachable: 0, skipped: 2 })).toBe("ok");
  });

  it("counts jobs per local day, with typical durations", () => {
    const start = new Date(2026, 11, 1).getTime(), end = new Date(2026, 11, 3).getTime();
    const days = hostDays([
      run(new Date(2026, 11, 1, 9), { ok: 2 }, 10), run(new Date(2026, 11, 1, 18), { ok: 2, changed: 1 }, 30),
      run(new Date(2026, 11, 2, 8), { failed: 1 }, 5),
    ], start, end);
    expect(days.map((d) => [d.runs, d.ok, d.changed, d.failed, d.successful])).toEqual([[2, 1, 1, 0, 2], [1, 0, 0, 1, 0]]);
    expect(days.map((d) => [d.median, d.p95])).toEqual([[10, 30], [5, 5]]);
  });
});
