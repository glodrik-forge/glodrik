// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import type { Counts, ResultStatus } from "../api";

/** Ansible's words for its results; their colours are theme.css's --glodrik-result-* (badges .glodrik-result-*,
 * charts statusColors), the same in both. */
export const RESULT_LOOK: Record<ResultStatus, { label: string }> = {
  ok: { label: "ok" },
  changed: { label: "changed" },
  failed: { label: "failed" },
  ignored: { label: "ignored" },
  unreachable: { label: "unreachable" },
  skipped: { label: "skipped" },
};

/** Recap counts split so they add up: ok here excludes changed. */
export function split(c: Counts): Record<ResultStatus, number> {
  return {
    ok: c.ok - c.changed,
    changed: c.changed,
    failed: c.failed,
    ignored: c.ignored,
    unreachable: c.unreachable,
    skipped: c.skipped,
  };
}

export function sum<T extends Counts>(rows: T[]): Counts {
  const out: Counts = { ok: 0, changed: 0, failed: 0, ignored: 0, unreachable: 0, skipped: 0 };
  for (const r of rows) for (const k of Object.keys(out) as (keyof Counts)[]) out[k] += r[k];
  return out;
}

/** The non-zero results as compact badges in their colours, e.g. "ok 5  changed 2  failed 1". */
export function ResultLabels({ counts }: { counts: Counts }) {
  const parts = Object.entries(split(counts)).filter(([, n]) => n > 0) as [ResultStatus, number][];
  if (!parts.length) return <span className="glodrik-muted">no results</span>;
  return (
    <span className="glodrik-result-badges">
      {parts.map(([s, n]) => (
        <span key={s} className={`glodrik-badge glodrik-badge-compact glodrik-result-${s}`}>
          {RESULT_LOOK[s].label} {n}
        </span>
      ))}
    </span>
  );
}
