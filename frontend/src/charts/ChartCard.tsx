import { Link } from "react-router";
import { Title } from "@patternfly/react-core";
import { Legend } from "./Legend";

/** A chart in a panel: its title (with a line below it, e.g. the period), a link to what it counts or something
 * else at the right (aside), the legend in a row, the chart. */
export function ChartCard({ title, subtitle, badge, link, aside, legend, children, className = "" }: {
  title: string; subtitle?: React.ReactNode; badge?: React.ReactNode; link?: { to: string; label: string }; aside?: React.ReactNode;
  className?: string; legend?: { key: string; label: string; color: string; value?: number | string }[];
  children: React.ReactNode;
}) {
  return (
    <section className={`glodrik-panel glodrik-chart-card ${className}`} aria-label={title}>
      <header className="glodrik-chart-card-head">
        {subtitle ? (
          <div>
            <Title headingLevel="h3" size="md">{title}{badge}</Title>
            <div className="glodrik-muted glodrik-small">{subtitle}</div>
          </div>
        ) : <Title headingLevel="h3" size="md">{title}{badge}</Title>}
        {legend && legend.length > 0 && <Legend items={legend} direction="row" label={`${title}: legend`} />}
        {link && <Link to={link.to} className="glodrik-chart-card-link">{link.label}</Link>}
        {aside && <div className="glodrik-chart-card-aside">{aside}</div>}
      </header>
      {children}
    </section>
  );
}
