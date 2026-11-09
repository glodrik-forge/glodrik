import { Link } from "react-router";
import { Title } from "@patternfly/react-core";
import { Legend } from "./Legend";

/** A chart in a panel: its title, a link to what it counts, the legend in a row, the chart. */
export function ChartCard({ title, link, legend, children, className = "" }: {
  title: string; link?: { to: string; label: string }; className?: string;
  legend?: { key: string; label: string; color: string; value?: number | string }[]; children: React.ReactNode;
}) {
  return (
    <section className={`sindri-panel sindri-chart-card ${className}`} aria-label={title}>
      <header className="sindri-chart-card-head">
        <Title headingLevel="h3" size="md">{title}</Title>
        {legend && legend.length > 0 && <Legend items={legend} direction="row" label={`${title}: legend`} />}
        {link && <Link to={link.to} className="sindri-chart-card-link">{link.label}</Link>}
      </header>
      {children}
    </section>
  );
}
