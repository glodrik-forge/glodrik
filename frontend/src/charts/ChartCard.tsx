// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { Title } from "@patternfly/react-core";
import { OpenListLink } from "../components/OpenListLink";
import { Legend } from "./Legend";

/** A chart in a panel: its title (with a line below it, e.g. the period), "Open list" to what it counts (link: its
 * address and the list's name) or something else at the right (aside), the legend in a row, the chart. */
export function ChartCard({
  title,
  subtitle,
  badge,
  link,
  aside,
  legend,
  children,
  className = "",
}: {
  title: string;
  subtitle?: React.ReactNode;
  badge?: React.ReactNode;
  link?: { to: string; list: string };
  aside?: React.ReactNode;
  className?: string;
  legend?: { key: string; label: string; color: string; value?: number | string }[];
  children: React.ReactNode;
}) {
  const legendContent = legend && legend.length > 0 && (
    <Legend items={legend} direction="row" label={`${title}: legend`} />
  );
  return (
    <section className={`glodrik-panel glodrik-chart-card ${className}`} aria-label={title}>
      <header className="glodrik-chart-card-head">
        <Title headingLevel="h3" size="md">
          {title}
          {badge}
        </Title>
        {!subtitle && legendContent}
        {link && <OpenListLink to={link.to} list={link.list} className="glodrik-chart-card-link" />}
        {aside && <div className="glodrik-chart-card-aside">{aside}</div>}
        {subtitle && (
          <div className="glodrik-chart-card-subhead">
            <span className="glodrik-muted glodrik-small">{subtitle}</span>
            {legendContent}
          </div>
        )}
      </header>
      {children}
    </section>
  );
}
