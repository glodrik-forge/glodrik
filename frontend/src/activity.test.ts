// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { sumDays } from "./components/ActivityCharts";

const row = (day: string, object_id: string, successful: number, failed = 0, error = 0) => ({
  day,
  object_id,
  runs: successful + failed + error,
  successful,
  failed,
  error,
  canceled: 0,
  median_duration: 3,
  p95_duration: 5,
});

describe("sync activity of the projects a list shows", () => {
  it("adds up the days of the projects in the list only", () => {
    const rows = [
      row("2026-11-24", "a", 1),
      row("2026-11-24", "b", 2, 1),
      row("2026-11-25", "b", 0, 1, 2),
      row("2026-11-25", "c", 4),
    ];
    expect(sumDays(rows, new Set(["a", "b"]))).toEqual([
      {
        day: "2026-11-24",
        runs: 4,
        successful: 3,
        failed: 1,
        error: 0,
        canceled: 0,
        median_duration: null,
        p95_duration: null,
      },
      {
        day: "2026-11-25",
        runs: 3,
        successful: 0,
        failed: 1,
        error: 2,
        canceled: 0,
        median_duration: null,
        p95_duration: null,
      },
    ]);
    expect(sumDays(rows, new Set())).toEqual([]);
    expect(sumDays(undefined, new Set(["a"]))).toBeUndefined();
  });
});
