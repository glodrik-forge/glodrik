import { Link } from "react-router";
import { Title } from "@patternfly/react-core";
import { Legend } from "./Legend";

/** A chart in a panel: its title (with a line below it, e.g. the period), a link to what it counts or something
 * else at the right (aside), the legend in a row, the chart. */
export function ChartCard({ title, subtitle, link, aside, legend, children, className = "" }: {
  title: string; subtitle?: React.ReactNode; link?: { to: string; label: string }; aside?: React.ReactNode;
  className?: string; legend?: { key: string; label: string; color: string; value?: number | string }[];
  children: React.ReactNode;
}) {
  return (
    <section className={`sindri-panel sindri-chart-card ${className}`} aria-label={title}>
      <header className="sindri-chart-card-head">
        {subtitle ? (
          <div>
            <Title headingLevel="h3" size="md">{title}</Title>
            <div className="sindri-muted sindri-small">{subtitle}</div>
          </div>
        ) : <Title headingLevel="h3" size="md">{title}</Title>}
        {legend && legend.length > 0 && <Legend items={legend} direction="row" label={`${title}: legend`} />}
        {link && <Link to={link.to} className="sindri-chart-card-link">{link.label}</Link>}
        {aside && <div className="sindri-chart-card-aside">{aside}</div>}
      </header>
      {children}
    </section>
  );
}
