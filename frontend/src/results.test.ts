// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { expect, it } from "vitest";
import { filterQuery } from "./api";
import { formatSeconds } from "./components/format";
import { split, sum } from "./components/Results";

const c = (ok: number, changed: number, failed = 0) => ({
  ok,
  changed,
  failed,
  ignored: 0,
  unreachable: 0,
  skipped: 0,
});

it("splits recap counts so they add up", () => {
  // As in PLAY RECAP, ok includes changed.
  expect(split(c(5, 2, 1))).toEqual({
    ok: 3,
    changed: 2,
    failed: 1,
    ignored: 0,
    unreachable: 0,
    skipped: 0,
  });
  expect(sum([c(5, 2), c(1, 0, 3)])).toEqual(c(6, 2, 3));
});

it("builds filter queries", () => {
  expect(filterQuery({})).toBe("");
  expect(filterQuery({ host: "web 1", status: ["failed", "unreachable"], task: "a&b" })).toBe(
    "host=web+1&status=failed&status=unreachable&task=a%26b",
  );
});

it("formats seconds", () => {
  expect(formatSeconds(null)).toBe("");
  expect(formatSeconds(0.0123)).toBe("12 ms");
  expect(formatSeconds(4.21)).toBe("4.2 s");
  expect(formatSeconds(185)).toBe("3m 5s");
  expect(formatSeconds(7322)).toBe("2h 2m");
});
