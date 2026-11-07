import { useContext } from "react";
import { Button } from "@patternfly/react-core";
import ChartLineIcon from "@patternfly/react-icons/dist/esm/icons/chart-line-icon";
import { MeContext } from "../me";

/** Opens a Grafana dashboard in a new tab. Only for system admins until Grafana is per organization. */
export function StatsLink({ href, children = "Statistics" }: { href: string; children?: React.ReactNode }) {
  if (!useContext(MeContext)?.is_admin) return null;
  return (
    <Button component="a" href={href} target="_blank" rel="noopener" variant="secondary" icon={<ChartLineIcon />}>
      {children}
    </Button>
  );
}
