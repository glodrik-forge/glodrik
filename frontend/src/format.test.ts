// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { afterEach, describe, expect, it } from "vitest";
import {
  formatClock,
  formatHour,
  formatDate,
  formatDateRange,
  formatDateTime,
  parseDate,
  setDateFormat,
} from "./components/format";

describe("date formats", () => {
  const at = new Date(2026, 10, 28, 15, 4, 7); // Sat
  afterEach(() => setDateFormat("iso"));
  it("reads ISO by default", () => {
    expect(formatDateTime(at)).toBe("2026-11-28 15:04");
    expect(formatDateTime(at, { seconds: true })).toBe("2026-11-28 15:04:07");
    expect(formatDate(at, { weekday: true, year: false })).toBe("Sat Nov-28");
    expect(formatDateRange(new Date(2026, 10, 22), at)).toBe("2026-11-22 – 2026-11-28");
    expect(formatDateRange(at, at)).toBe("2026-11-28");
  });
  it("follows the chosen format", () => {
    setDateFormat("eu");
    expect(formatDateTime(at)).toBe("28.11.2026 15:04");
    expect(formatDate(at, { year: false })).toBe("28.11.");
    setDateFormat("uk");
    expect(formatDateTime(at)).toBe("28/11/2026 15:04");
    setDateFormat("us");
    expect(formatDateTime(at)).toBe("11/28/2026 3:04 PM");
    expect(formatClock(new Date(2026, 10, 28, 0, 5))).toBe("12:05 AM");
    setDateFormat("nonsense"); // unknown: unchanged
    expect(formatDate(at)).toBe("11/28/2026");
  });
  it("names hours for axes", () => {
    expect(formatHour(3)).toBe("03");
    expect(formatHour(15, { minutes: true })).toBe("15:00");
    setDateFormat("us");
    expect([formatHour(0), formatHour(12), formatHour(15)]).toEqual(["12 AM", "12 PM", "3 PM"]);
  });
  it("in another time zone", () => {
    expect(formatDateTime("2026-11-28T23:30:00Z", { zone: "Europe/Vienna" })).toBe(
      "2026-11-29 00:30",
    );
  });
  it("parses typed dates in the format", () => {
    expect(parseDate("2026-11-28")).toBe("2026-11-28");
    expect(parseDate("2026-02-30")).toBeNull();
    expect(parseDate("tomorrow")).toBeNull();
    setDateFormat("eu");
    expect(parseDate("28.11.2026")).toBe("2026-11-28");
    expect(parseDate("1.2.2027")).toBe("2027-02-01");
    setDateFormat("us");
    expect(parseDate("11/28/2026")).toBe("2026-11-28");
  });
});
