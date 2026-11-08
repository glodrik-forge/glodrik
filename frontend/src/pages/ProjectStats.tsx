import { useMemo, useState } from "react";
import { Link } from "react-router";
import { Alert, Button, Flex, TextInput, Title, ToggleGroup, ToggleGroupItem, Tooltip } from "@patternfly/react-core";
import CodeBranchIcon from "@patternfly/react-icons/dist/esm/icons/code-branch-icon";
import ExternalLinkAltIcon from "@patternfly/react-icons/dist/esm/icons/external-link-alt-icon";
import { api, type Compared, type Project, type ProjectStats } from "../api";
import { GrafanaPanel } from "../components/GrafanaPanel";
import { ChoiceFilter } from "../components/Permissions";
import { formatSeconds } from "../components/format";
import { useLoad } from "../components/useLoad";
import { DASHBOARDS, dashboardUrl, PANELS } from "../grafana";
import { useGrafanaOrg } from "../org";
import { useTheme } from "../theme";
import "./project-stats.css";

type Range = "24h" | "7d" | "30d" | "custom";
const RANGES: { key: Range; label: string; ms: number }[] = [
  { key: "24h", label: "24 hours", ms: 864e5 },
  { key: "7d", label: "7 days", ms: 7 * 864e5 },
  { key: "30d", label: "30 days", ms: 30 * 864e5 },
];
const DAY = 864e5;

/** The browser's time zone for the heatmap, if it's a plain IANA name. */
function timeZone(): string {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  return /^[A-Za-z0-9_+\-/]{1,64}$/.test(tz) ? tz : "UTC";
}

const isoDate = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60e3).toISOString().slice(0, 10);

/** A small trend line over the period's days, missing days as zero. */
function Sparkline({ values }: { values: number[] }) {
  if (values.length < 2 || values.every((v) => v === 0)) return null;
  const max = Math.max(...values) || 1;
  const w = 120, h = 32;
  const pts = values.map((v, i) => `${(i * w) / (values.length - 1)},${h - 2 - (v / max) * (h - 4)}`).join(" ");
  return (
    <svg className="sindri-sparkline" viewBox={`0 0 ${w} ${h}`} width={w} height={h} aria-hidden>
      <polyline points={pts} fill="none" />
    </svg>
  );
}

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** Job starts per weekday and hour: a grid, darker for more. */
function Heatmap({ counts, tz }: { counts: number[][]; tz: string }) {
  const max = Math.max(1, ...counts.flat());
  return (
    <section className="sindri-panel sindri-heatmap" aria-label="Activity heatmap">
      <Title headingLevel="h3" size="md">Activity heatmap</Title>
      <div className="sindri-muted sindri-small">Job starts · {tz}</div>
      <div className="sindri-heatmap-body">
        <div className="sindri-heatmap-grid" role="table" aria-label="Job starts per weekday and hour">
          {counts.map((row, d) => (
            <div key={d} className="sindri-heatmap-row" role="row">
              <span className="sindri-heatmap-day" role="rowheader">{WEEKDAYS[d]}</span>
              {row.map((n, h) => (
                <Tooltip key={h} content={`${WEEKDAYS[d]} ${String(h).padStart(2, "0")}:00: ${n} job${n === 1 ? "" : "s"}`}>
                  <span role="cell" tabIndex={-1} className="sindri-heatmap-cell" aria-label={`${WEEKDAYS[d]} ${h}:00, ${n}`}
                    style={n ? { opacity: 0.25 + (0.75 * n) / max } : undefined} data-empty={n ? undefined : ""} />
                </Tooltip>
              ))}
            </div>
          ))}
          <div className="sindri-heatmap-row sindri-heatmap-hours" aria-hidden>
            <span className="sindri-heatmap-day" />
            {Array.from({ length: 24 }, (_, h) => <span key={h}>{h % 4 === 0 ? String(h).padStart(2, "0") : ""}</span>)}
          </div>
        </div>
        <div className="sindri-heatmap-legend" aria-hidden>
          <span>High</span><span className="sindri-heatmap-scale" /><span>Low</span>
        </div>
      </div>
    </section>
  );
}

/** A figure with how it compares to the period before; better: which direction is good (none: neutral). */
function Kpi({ title, value, compared, delta, better, trend }: {
  title: string; value: string; compared: Compared; delta: (cur: number, prev: number) => string;
  better?: "up" | "down"; trend?: number[];
}) {
  const { current: cur, previous: prev } = compared;
  let note = "nothing to compare with", tone = "neutral";
  if (cur !== null && prev !== null) {
    note = delta(cur, prev);
    if (better && cur !== prev) tone = (cur > prev) === (better === "up") ? "good" : "bad";
  }
  return (
    <section className="sindri-panel sindri-kpi" aria-label={title}>
      <div className="sindri-kpi-title">{title}</div>
      <div className="sindri-kpi-main">
        <div className="sindri-kpi-value">{value}</div>
        {trend && <Sparkline values={trend} />}
      </div>
      <div className={`sindri-kpi-note sindri-kpi-${tone}`}>{note}</div>
    </section>
  );
}

const signed = (n: number, unit = "") => `${n > 0 ? "+" : n < 0 ? "−" : "±"}${Math.abs(n)}${unit}`;

/** Grafana's panel in a frame of Sindri's. */
export function Chart({ panel, orgId, vars, from, to, height, legendPosition }: {
  panel: { dashboard: string; id: number; title: string }; orgId: number | null; vars: Record<string, string>;
  from: string; to: string; height: number; legendPosition?: "bottom" | "header";
}) {
  return (
    <div className="sindri-panel sindri-chart">
      <GrafanaPanel panel={panel} orgId={orgId} vars={vars} from={from} to={to} height={height} legendPosition={legendPosition} />
    </div>
  );
}

export function ProjectStatsTab({ p }: { p: Project }) {
  const grafanaOrg = useGrafanaOrg(p.organization_id);
  const { theme } = useTheme();
  const [range, setRange] = useState<Range>("30d");
  const [custom, setCustom] = useState(() => ({ from: isoDate(new Date(Date.now() - 30 * DAY)), to: isoDate(new Date()) }));
  const [template, setTemplate] = useState("all");
  const [inventory, setInventory] = useState("all");
  const [branch, setBranch] = useState("all");
  const [ee, setEe] = useState("all");
  // The period: presets end now (rounded to the minute, so it doesn't change on every render).
  const [now] = useState(() => Math.floor(Date.now() / 60e3) * 60e3);
  const period = useMemo(() => {
    if (range === "custom") {
      const start = new Date(`${custom.from}T00:00:00`).getTime();
      const end = new Date(`${custom.to}T00:00:00`).getTime() + DAY;
      return { start, end, grafana: { from: String(start), to: String(end) } };
    }
    const ms = RANGES.find((r) => r.key === range)!.ms;
    return { start: now - ms, end: now, grafana: { from: `now-${range}`, to: "now" } };
  }, [range, custom, now]);
  const valid = Number.isFinite(period.start) && Number.isFinite(period.end) && period.start < period.end;

  const params = new URLSearchParams({ start: new Date(period.start).toISOString(), end: new Date(period.end).toISOString() });
  if (template !== "all") params.set("template", template);
  if (inventory !== "all") params.set("inventory", inventory);
  if (branch !== "all") params.set("branch", branch);
  if (ee !== "all") params.set("ee", ee);
  params.set("tz", timeZone());
  const query = params.toString();
  const stats = useLoad((s) => (valid ? api.get<ProjectStats>(`/projects/${p.id}/stats?${query}`, s)
    : Promise.resolve(undefined)), [p.id, query, valid]);
  const st = stats.data;

  const vars = { project: p.id, template, inventory, branch, ee };
  const days = useMemo(() => {
    // One entry per day of the period, so gaps show as zero.
    const byDay = new Map((st?.days ?? []).map((d) => [d.day, d]));
    const out: { runs: number; median: number }[] = [];
    for (let t = new Date(isoDate(new Date(period.start))).getTime(); t < period.end; t += DAY) {
      const d = byDay.get(new Date(t).toISOString().slice(0, 10));
      out.push({ runs: d?.runs ?? 0, median: d?.median_duration ?? 0 });
    }
    return out;
  }, [st, period]);
  const fmtDate = (ms: number) => new Date(ms).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  const label = range === "custom" ? `${Math.round((period.end - period.start) / DAY)} days`
    : RANGES.find((r) => r.key === range)!.label;
  const option = (all: string, list: { value: string; label: string }[], chosen: string) =>
    [{ value: "all", label: all }, ...list, ...(chosen !== "all" && !list.some((o) => o.value === chosen)
      ? [{ value: chosen, label: chosen }] : [])];
  const branchName = (b: string | null) => b ?? `${p.synced_branch ?? "default branch"} (default)`;
  const sy = st?.syncs;

  return (
    <div className="sindri-stats">
      <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}
        flexWrap={{ default: "wrap" }} gap={{ default: "gapMd" }}>
        <div>
          <Title headingLevel="h2" size="xl">Project statistics</Title>
          <p className="sindri-muted">Job runs of this project and the health of its syncs.</p>
        </div>
        <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}>
          <ToggleGroup aria-label="Period">
            {RANGES.map((r) => (
              <ToggleGroupItem key={r.key} text={r.label} isSelected={range === r.key} onChange={() => setRange(r.key)} />
            ))}
            <ToggleGroupItem text="Custom" isSelected={range === "custom"} onChange={() => setRange("custom")} />
          </ToggleGroup>
          {grafanaOrg !== null && (
            <Button variant="secondary" component="a" target="_blank" rel="noopener noreferrer" icon={<ExternalLinkAltIcon />}
              iconPosition="end" href={dashboardUrl(DASHBOARDS.project, grafanaOrg, vars, theme, period.grafana)}>
              Open in Grafana
            </Button>
          )}
        </Flex>
      </Flex>

      <Flex className="sindri-stats-filters" gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}
        flexWrap={{ default: "wrap" }}>
        <ChoiceFilter label="Template" value={template} onChange={setTemplate}
          options={option("All", (st?.filters.templates ?? []).map((t) => ({ value: t.id, label: t.name })), template)} />
        <ChoiceFilter label="Inventory" value={inventory} onChange={setInventory}
          options={option("All", (st?.filters.inventories ?? []).map((i) => ({ value: i.id, label: i.name })), inventory)} />
        <ChoiceFilter label="Branch" value={branch} onChange={setBranch}
          options={option("All", (st?.filters.branches ?? []).map((b) => ({ value: b ?? "default", label: branchName(b) })), branch)} />
        <ChoiceFilter label="Environment" value={ee} onChange={setEe}
          options={option("All", (st?.filters.ee_images ?? []).map((e) => ({ value: e, label: e })), ee)} />
        {range === "custom" && (
          <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}>
            <TextInput type="date" aria-label="From" value={custom.from} className="sindri-date"
              onChange={(_e, v) => setCustom((c) => ({ ...c, from: v }))} />
            <span className="sindri-muted">to</span>
            <TextInput type="date" aria-label="To" value={custom.to} className="sindri-date"
              onChange={(_e, v) => setCustom((c) => ({ ...c, to: v }))} />
          </Flex>
        )}
        <span className="sindri-muted sindri-stats-period">
          {valid ? <>{fmtDate(period.start)} – {fmtDate(period.end - 1)} · Compared with the previous {label}</> : "Choose a start before the end"}
        </span>
      </Flex>

      {stats.error && <Alert variant="danger" isInline isPlain title={stats.error} />}

      <div className="sindri-kpis">
        <Kpi title="Job runs" value={String(st?.runs.current ?? "–")} compared={st?.runs ?? { current: null, previous: null }}
          delta={(c, pv) => (pv ? `${signed(Math.round((100 * (c - pv)) / pv), "%")} vs previous period` : `${signed(c)} vs previous period`)}
          trend={days.map((d) => d.runs)} />
        <Kpi title="Success rate"
          value={st?.successful_percent.current != null ? `${st.successful_percent.current.toFixed(1)}%` : "–"}
          compared={st?.successful_percent ?? { current: null, previous: null }} better="up"
          delta={(c, pv) => `${signed(Math.round((c - pv) * 10) / 10)} percentage points`} />
        <Kpi title="Median duration" value={st?.median_duration.current != null ? formatSeconds(st.median_duration.current) : "–"}
          compared={st?.median_duration ?? { current: null, previous: null }} better="down"
          delta={(c, pv) => (c === pv ? "as before" : `${formatSeconds(Math.abs(c - pv))} ${c < pv ? "faster" : "slower"}`)}
          trend={days.map((d) => d.median)} />
        <Kpi title="Unique hosts" value={String(st?.hosts.current ?? "–")} compared={st?.hosts ?? { current: null, previous: null }}
          delta={(c, pv) => `${signed(c - pv)} host${Math.abs(c - pv) === 1 ? "" : "s"}`} />
      </div>

      {grafanaOrg === null ? (
        <Alert variant="info" isInline isPlain title="The charts appear once the organization's Grafana is set up." />
      ) : valid && (
        <>
          <div className="sindri-stats-row sindri-stats-row-wide">
            <Chart panel={PANELS.projectActivity} orgId={grafanaOrg} vars={vars} {...period.grafana} height={225} />
            <Chart panel={PANELS.projectDuration} orgId={grafanaOrg} vars={vars} {...period.grafana} height={225} />
          </div>
          <div className="sindri-stats-row">
            <Chart panel={PANELS.projectPlaybooks} orgId={grafanaOrg} vars={vars} {...period.grafana} height={220} />
            <Chart panel={PANELS.projectFailures} orgId={grafanaOrg} vars={vars} {...period.grafana} height={220} />
            {st && <Heatmap counts={st.heatmap} tz={timeZone()} />}
          </div>
        </>
      )}

      {p.kind === "git" && sy && (
        <section className="sindri-panel sindri-sync-health" aria-label="Repository sync health">
          <span className="sindri-sync-health-title"><CodeBranchIcon /> Repository sync health</span>
          <span><strong>{sy.count}</strong> sync{sy.count === 1 ? "" : "s"}</span>
          <span className={sy.successful_percent === 100 ? "sindri-kpi-good" : sy.successful_percent !== null ? "sindri-kpi-bad" : ""}>
            {sy.successful_percent !== null ? `${sy.successful_percent.toFixed(1)}% successful` : "none finished"}
          </span>
          <span>Median {sy.median_duration !== null ? formatSeconds(sy.median_duration) : "–"}</span>
          <span className="sindri-sync-ticks" aria-label="Syncs in the period, oldest first">
            {sy.recent.map((t) => (
              <Tooltip key={t.id} content={`${t.status}, ${new Date(t.created_at).toLocaleString()}`}>
                <Link to={`/jobs/${t.id}`} className={`sindri-tick sindri-tick-${t.status}`} aria-label={`Sync ${t.status}`} />
              </Tooltip>
            ))}
          </span>
          {sy.last_failure && (
            <span className="sindri-muted sindri-small">
              Last failure: {sy.last_failure_job_id ? <Link to={`/jobs/${sy.last_failure_job_id}`}>{sy.last_failure}</Link> : sy.last_failure}
            </span>
          )}
          <Link to="?tab=jobs&template=sync" className="sindri-sync-health-link">View sync history</Link>
        </section>
      )}
    </div>
  );
}
