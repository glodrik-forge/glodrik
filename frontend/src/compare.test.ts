// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { diffLines, durationChanged } from "./compare";

describe("durationChanged", () => {
  it("marks large changes only", () => {
    expect(durationChanged(2, 20)).toBe(true);
    expect(durationChanged(20, 2)).toBe(true);
    expect(durationChanged(10, 16)).toBe(false);
    expect(durationChanged(0.1, 3)).toBe(false);
    expect(durationChanged(null, 30)).toBe(false);
  });
});

describe("diffLines", () => {
  it("marks the lines only one side has", () => {
    const { onlyA, onlyB } = diffLines(
      ["ok: [web1]", "msg: a", "end"],
      ["ok: [web1]", "msg: b", "extra", "end"],
    );
    expect([...onlyA]).toEqual([1]);
    expect([...onlyB]).toEqual([1, 2]);
  });
  it("handles empty sides", () => {
    expect([...diffLines([], ["x"]).onlyB]).toEqual([0]);
    expect(diffLines(["x"], ["x"]).onlyA.size).toBe(0);
  });
});
