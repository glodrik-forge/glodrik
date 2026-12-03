// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A dashboard figure: its title, the value with an optional visualization beside it (a sparkline, a share bar),
 * a note and the comparison with the period before (tone: better or worse). */
export function MetricCard({
  title,
  value,
  note,
  compare,
  visualization,
  tone,
}: {
  title: string;
  value: string;
  note?: React.ReactNode;
  compare?: React.ReactNode;
  visualization?: React.ReactNode;
  tone?: "good" | "bad";
}) {
  return (
    <section className="glodrik-panel glodrik-kpi" aria-label={title}>
      <div className="glodrik-kpi-title">{title}</div>
      <div className="glodrik-kpi-main">
        <div className="glodrik-kpi-value">{value}</div>
        {visualization}
      </div>
      {note && <div className="glodrik-kpi-note">{note}</div>}
      {compare && (
        <div className={`glodrik-kpi-note${tone ? ` glodrik-kpi-${tone}` : ""}`}>{compare}</div>
      )}
    </section>
  );
}
