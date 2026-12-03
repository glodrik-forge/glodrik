// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Comparing two runs (pages/Compare.tsx): what counts as a change, and which output lines differ. */
import type { ResultStatus } from "./api";

/** [task index, host index, A's result, A's seconds, B's result, B's seconds], as GET /jobs/compare returns it. */
export type Cell = [
  number,
  number,
  ResultStatus | null,
  number | null,
  ResultStatus | null,
  number | null,
];

/** A duration that changed a lot: by 5 s or more, and by half the longer one or more (2 s to 20 s; not 10 s to 16 s). */
export function durationChanged(a: number | null, b: number | null): boolean {
  if (a === null || b === null) return false;
  const d = Math.abs(b - a);
  return d >= 5 && d >= Math.max(a, b) / 2;
}

/** The lines only in a and only in b (their indexes), by the longest common subsequence; outputs too large for
 * that mark nothing. */
export function diffLines(a: string[], b: string[]): { onlyA: Set<number>; onlyB: Set<number> } {
  if (a.length * b.length > 4_000_000) return { onlyA: new Set(), onlyB: new Set() };
  const n = a.length,
    m = b.length;
  const lcs: Uint32Array[] = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      lcs[i][j] = a[i] === b[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
    }
  }
  const onlyA = new Set<number>(),
    onlyB = new Set<number>();
  let i = 0,
    j = 0;
  while (i < n && j < m) {
    if (a[i] === b[j]) {
      i++;
      j++;
    } else if (lcs[i + 1][j] >= lcs[i][j + 1]) onlyA.add(i++);
    else onlyB.add(j++);
  }
  while (i < n) onlyA.add(i++);
  while (j < m) onlyB.add(j++);
  return { onlyA, onlyB };
}
