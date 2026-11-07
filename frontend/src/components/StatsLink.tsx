import { Button } from "@patternfly/react-core";
import ChartLineIcon from "@patternfly/react-icons/dist/esm/icons/chart-line-icon";

/** Opens a Grafana dashboard in a new tab; nothing while there's no href (organization not synced). */
export function StatsLink({ href, children = "Statistics" }: { href: string | null; children?: React.ReactNode }) {
  if (!href) return null;
  return (
    <Button component="a" href={href} target="_blank" rel="noopener" variant="secondary" icon={<ChartLineIcon />}>
      {children}
    </Button>
  );
}
