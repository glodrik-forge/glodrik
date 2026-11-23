import { describe, expect, it } from "vitest";
import { formatStart } from "./pages/JobRuns";

describe("formatStart", () => {
  const now = new Date(2026, 10, 8, 20, 0);
  const at = (d: Date) => d.toISOString();
  const time = (d: Date) => d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  it("says today and yesterday", () => {
    const today = new Date(2026, 10, 8, 19, 6), yesterday = new Date(2026, 10, 7, 23, 59);
    expect(formatStart(at(today), now)).toBe(`Today, ${time(today)}`);
    expect(formatStart(at(yesterday), now)).toBe(`Yesterday, ${time(yesterday)}`);
  });
  it("gives the date before, with the year only if it isn't this one", () => {
    expect(formatStart(at(new Date(2026, 10, 3, 17, 0)), now)).not.toMatch(/2026/);
    expect(formatStart(at(new Date(2025, 10, 3, 17, 0)), now)).toMatch(/2025/);
  });
});
