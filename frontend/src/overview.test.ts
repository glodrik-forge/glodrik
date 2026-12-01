// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { change, whenNext } from "./pages/Overview";

describe("overview", () => {
  it("says when a schedule runs next", () => {
    const now = new Date(2026, 10, 25, 9, 0).getTime();
    const at = (d: number, h: number, m = 0) => new Date(2026, 10, d, h, m).toISOString();
    expect(whenNext(at(25, 12), now)).toMatch(/^Today 12[:.]00/);
    expect(whenNext(at(26, 2), now)).toMatch(/^Tomorrow 0?2[:.]00/);
    expect(whenNext(at(27, 3), now)).not.toMatch(/^(Today|Tomorrow)/);
  });
  it("compares with the period before", () => {
    expect(change(118, 100, 7)).toBe("+18% vs previous 7 days");
    expect(change(80, 100, 30)).toBe("-20% vs previous 30 days");
    expect(change(5, 0, 7)).toBe("None in the previous 7 days");
  });
});
