// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { ChartCard, Legend, ShareBar } from "../charts";

/** Shows how a total breaks down, alongside a link to the underlying list. */
export function ShareSummary({
  title,
  link,
  parts,
  noun,
}: {
  title: string;
  link: { to: string; list: string };
  noun: string;
  parts: { key: string; label: string; color: string; value: number }[];
}) {
  const shown = parts.filter((p) => p.value);
  const total = parts.reduce((n, p) => n + p.value, 0);
  return (
    <ChartCard title={title} link={link}>
      <ShareBar parts={parts} label={title} />
      <div className="glodrik-share-summary glodrik-small">
        <span className="glodrik-muted">
          {total} {noun}
        </span>
        {shown.length > 0 && <Legend items={shown} direction="row" label={`${title} breakdown`} />}
      </div>
    </ChartCard>
  );
}
