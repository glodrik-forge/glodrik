import { Label, LabelGroup } from "@patternfly/react-core";
import type { Counts, ResultStatus } from "../api";

export const RESULT_LOOK: Record<ResultStatus, { color: "green" | "yellow" | "red" | "purple" | "orangered" | "blue" | "grey"; label: string }> = {
  ok: { color: "green", label: "ok" },
  changed: { color: "yellow", label: "changed" },
  failed: { color: "red", label: "failed" },
  ignored: { color: "purple", label: "ignored" },
  unreachable: { color: "orangered", label: "unreachable" },
  skipped: { color: "blue", label: "skipped" },
};

/** Recap counts split so they add up: ok here excludes changed. */
export function split(c: Counts): Record<ResultStatus, number> {
  return { ok: c.ok - c.changed, changed: c.changed, failed: c.failed, ignored: c.ignored,
    unreachable: c.unreachable, skipped: c.skipped };
}

export function sum<T extends Counts>(rows: T[]): Counts {
  const out: Counts = { ok: 0, changed: 0, failed: 0, ignored: 0, unreachable: 0, skipped: 0 };
  for (const r of rows) for (const k of Object.keys(out) as (keyof Counts)[]) out[k] += r[k];
  return out;
}

/** The non-zero results as compact labels, e.g. "ok 5  changed 2  failed 1". */
export function ResultLabels({ counts }: { counts: Counts }) {
  const parts = Object.entries(split(counts)).filter(([, n]) => n > 0) as [ResultStatus, number][];
  if (!parts.length) return <span className="sindri-muted">no results</span>;
  return (
    <LabelGroup numLabels={6}>
      {parts.map(([s, n]) => <Label key={s} color={RESULT_LOOK[s].color} isCompact>{RESULT_LOOK[s].label} {n}</Label>)}
    </LabelGroup>
  );
}
