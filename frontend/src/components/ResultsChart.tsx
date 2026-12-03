// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import type { JobHost, ResultStatus } from "../api";
import { Donut, statusColors, useChartTokens } from "../charts";
import { RESULT_LOOK, split, sum } from "./Results";

/** The job's task results over all hosts; selecting a result filters the output. */
export default function ResultsChart({
  hosts,
  onSelect,
}: {
  hosts: JobHost[];
  onSelect: (s: ResultStatus) => void;
}) {
  const t = useChartTokens();
  const colors = statusColors(t);
  const parts = (Object.entries(split(sum(hosts))) as [ResultStatus, number][]).map(([s, n]) => ({
    key: s,
    label: RESULT_LOOK[s].label,
    color: colors[s]!,
    value: n,
  }));
  const total = parts.reduce((n, p) => n + p.value, 0);
  if (!total) return null;
  return (
    <div className="glodrik-results-chart">
      <Donut
        parts={parts}
        title={String(total)}
        subtitle="results"
        label="Task results over all hosts; select a result to filter the output"
        onClick={(s) => onSelect(s as ResultStatus)}
        size={170}
      />
    </div>
  );
}
