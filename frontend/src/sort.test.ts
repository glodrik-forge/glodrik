// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { useSort } from "./components/useSort";

const rows = [
  { n: "b10", d: 3 },
  { n: "B2", d: null },
  { n: "a", d: 1 },
];

describe("useSort", () => {
  it("sorts naturally, case-insensitively, empty values last both ways", () => {
    const { result } = renderHook(() =>
      useSort(rows, { name: (r) => r.n, day: (r) => r.d }, { key: "name", dir: "asc" }),
    );
    expect(result.current.sorted.map((r) => r.n)).toEqual(["a", "B2", "b10"]);
    act(() => result.current.th("day")!.onSort!({} as never, 1, "desc" as never, {} as never));
    expect(result.current.sorted.map((r) => r.d)).toEqual([3, 1, null]);
    act(() => result.current.th("day")!.onSort!({} as never, 1, "asc" as never, {} as never));
    expect(result.current.sorted.map((r) => r.d)).toEqual([1, 3, null]);
  });
});
