// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Sorting a list by its column headers (AGENTS.md, "Tables"): in the browser (useSort), or by the API for lists
// it pages (sortHeader: JobRuns, AuditLog).

import type { ThProps } from "@patternfly/react-table";
import { useMemo, useState } from "react";

export type SortDir = "asc" | "desc";
type Value = string | number | null | undefined;

const compare = (a: Value, b: Value) => {
  if (a === b) return 0;
  if (a === null || a === undefined || a === "") return 1; // empty last, whichever way
  if (b === null || b === undefined || b === "") return -1;
  return typeof a === "number" && typeof b === "number"
    ? a - b
    : String(a).localeCompare(String(b), undefined, { sensitivity: "base", numeric: true });
};

/** rows sorted by one of keys (a value per row), and `th(key)` for a header's `sort` prop. Ties keep the
 * rows' order. Empty values go last in both directions. Without `initial` the rows keep the order they came in
 * (newest first, the order tasks ran) until a header is clicked. */
export function useSort<T>(
  rows: T[],
  keys: Record<string, (row: T) => Value>,
  initial: { key: string; dir: SortDir } = { key: "", dir: "asc" },
) {
  const [by, setBy] = useState(initial);
  const names = Object.keys(keys);
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  const sorted = useMemo(() => {
    const value = keys[by.key];
    if (!value) return rows;
    const sign = by.dir === "asc" ? 1 : -1;
    return rows
      .map((r, i) => ({ r, i }))
      .sort((x, y) => {
        const a = value(x.r),
          b = value(y.r);
        const empty = (v: Value) => v === null || v === undefined || v === "";
        if (empty(a) || empty(b)) return compare(a, b) || x.i - y.i;
        return sign * compare(a, b) || x.i - y.i;
      })
      .map((x) => x.r);
  }, [rows, by]);
  return { sorted, th: sortHeader(names, by, setBy), by };
}

/** `th(key)` for a header's `sort` prop, for the column names, the current sort and what changes it. */
export function sortHeader(
  names: string[],
  by: { key: string; dir: SortDir },
  set: (by: { key: string; dir: SortDir }) => void,
) {
  return (key: string): ThProps["sort"] => ({
    columnIndex: names.indexOf(key),
    sortBy: { index: names.indexOf(by.key), direction: by.dir, defaultDirection: "asc" },
    onSort: (_e, _index, dir) => set({ key, dir: dir as SortDir }),
  });
}
