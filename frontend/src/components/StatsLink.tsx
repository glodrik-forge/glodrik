import { Button } from "@patternfly/react-core";
import ChartLineIcon from "@patternfly/react-icons/dist/esm/icons/chart-line-icon";

/** Opens a Grafana dashboard in a new tab. */
export function StatsLink({ href, children = "Statistics" }: { href: string; children?: React.ReactNode }) {
  return (
    <Button component="a" href={href} target="_blank" rel="noopener" variant="secondary" icon={<ChartLineIcon />}>
      {children}
    </Button>
  );
}
