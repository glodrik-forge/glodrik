import { ChartDonut } from "@patternfly/react-charts/victory";
import type { JobHost, ResultStatus } from "../api";
import { RESULT_LOOK, split, sum } from "./Results";

const CHART_COLORS: Record<ResultStatus, string> = {
  ok: "#3e8635", changed: "#f0ab00", failed: "#c9190b", ignored: "#5752d1", unreachable: "#7d1007", skipped: "#2b9af3",
};

/** The job's task results over all hosts; selecting a result filters the output. */
export default function ResultsChart({ hosts, onSelect }: { hosts: JobHost[]; onSelect: (s: ResultStatus) => void }) {
  const parts = Object.entries(split(sum(hosts))).filter(([, n]) => n > 0) as [ResultStatus, number][];
  const total = parts.reduce((n, [, v]) => n + v, 0);
  if (!total) return null;
  return (
    <div className="sindri-results-chart" style={{ height: 200, width: 360 }}>
      <ChartDonut
        ariaTitle="Task results"
        ariaDesc="Task results over all hosts; select a result to filter the output"
        constrainToVisibleArea
        data={parts.map(([s, n]) => ({ x: s, y: n }))}
        colorScale={parts.map(([s]) => CHART_COLORS[s])}
        labels={({ datum }) => `${datum.x}: ${datum.y}`}
        legendData={parts.map(([s, n]) => ({ name: `${RESULT_LOOK[s].label}: ${n}` }))}
        legendOrientation="vertical"
        legendPosition="right"
        padding={{ bottom: 10, left: 10, right: 160, top: 10 }}
        title={String(total)}
        subTitle="results"
        width={360}
        height={200}
        events={[{
          target: "data",
          eventHandlers: {
            onClick: () => [{ target: "data", mutation: (props: { datum: { x: ResultStatus } }) => {
              onSelect(props.datum.x);
              return null;
            } }],
          },
        }]}
      />
    </div>
  );
}

