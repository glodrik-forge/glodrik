// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { parseMonthdays, parseTimes } from "./pages/ScheduleForm";

describe("schedule form fields", () => {
  it("reads times of the day", () => {
    expect(parseTimes("3:00, 15:30")).toEqual(["03:00", "15:30"]);
    expect(parseTimes("24:00")).toBeNull();
    expect(parseTimes("noon")).toBeNull();
    expect(parseTimes("3:00 AM, 3:30 pm, 12:00 AM, 12:15 PM")).toEqual([
      "03:00",
      "15:30",
      "00:00",
      "12:15",
    ]);
    expect(parseTimes("13:00 PM")).toBeNull();
  });
  it("reads days of the month", () => {
    expect(parseMonthdays("1, 15 last")).toEqual([1, 15, -1]);
    expect(parseMonthdays("0")).toBeNull();
    expect(parseMonthdays("32")).toBeNull();
  });
});
