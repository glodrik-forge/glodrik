import { useCallback, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { Alert, Flex, TextInput, Title, ToggleGroup, ToggleGroupItem, Tooltip } from "@patternfly/react-core";
import CodeBranchIcon from "@patternfly/react-icons/dist/esm/icons/code-branch-icon";
import { api, type Compared, type ProjectStats } from "../api";
import { ChartCard, Heatmap, HBars, Lines, Sparkline, statusColors, TimeBars, useChartTokens } from "../charts";
import { ChoiceFilter } from "../components/Permissions";
import { formatSeconds } from "../components/format";
import { useLoad } from "../components/useLoad";
import "./project-stats.css";
import type { ObjectScope } from "./JobRuns";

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

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const HOURS = Array.from({ length: 24 }, (_, h) => String(h).padStart(2, "0"));

/** Job starts per weekday and hour: a grid, darker for more. */
function ActivityHeatmap({ counts, tz }: { counts: number[][]; tz: string }) {
  const cellTitle = useCallback((d: number, h: number, n: number) =>
    `${WEEKDAYS[d]} ${HOURS[h]}:00: ${n} job${n === 1 ? "" : "s"}`, []);
  return (
    <section className="glodrik-panel glodrik-heatmap" aria-label="Activity heatmap">
      <Title headingLevel="h3" size="md">Activity heatmap</Title>
      <div className="glodrik-muted glodrik-small">Job starts · {tz}</div>
      <Heatmap rows={WEEKDAYS} columns={HOURS} values={counts} label="Job starts per weekday and hour" cellTitle={cellTitle} />
    </section>
  );
}

/** One entry per local day from start to end (the API counts in the same time zone), gaps as zero. */
export function dayList(days: ProjectStats["days"] | undefined, start: number, end: number): Day[] {
  const byDay = new Map((days ?? []).map((x) => [x.day, x]));
  const out: Day[] = [];
  const d = new Date(start);
  d.setHours(0, 0, 0, 0);
  while (d.getTime() < end) {
    const next = new Date(d);
    next.setDate(d.getDate() + 1);
    const f = byDay.get(isoDate(d));
    out.push({
      key: isoDate(d), start: d.getTime(), end: next.getTime(),
      label: d.toLocaleDateString(undefined, { day: "numeric", month: "short" }),
      runs: f?.runs ?? 0, successful: f?.successful ?? 0, failed: f?.failed ?? 0, canceled: f?.canceled ?? 0,
      median: f?.median_duration ?? null, p95: f?.p95_duration ?? null,
    });
    d.setTime(next.getTime());
  }
  return out;
}

export type Day = {
  key: string; start: number; end: number; label: string; runs: number; successful: number; failed: number;
  canceled: number; median: number | null; p95: number | null;
};

const legendOf = (series: { key: string; label: string; color: string }[], values?: number[]) =>
  series.map((x, i) => ({ key: x.key, label: x.label, color: x.color, value: values?.[i] }));

/** Job activity by status and execution duration over the days, new commits marked: on the Statistics and
 * the Job runs tab. onDay: a bar (with its status) or a day's column (without). */
export function ActivityCharts({ days, commits, link, onDay, height = 190 }: {
  days: Day[]; commits: ProjectStats["commits"]; link?: { to: string; label: string }; height?: number;
  onDay: (day: Day, status: string | null) => void;
}) {
  const t = useChartTokens();
  const colors = statusColors(t);
  const labels = days.map((d) => d.label);
  const marks = useMemo(() => commits.flatMap((c) => {
    const index = days.findIndex((d) => d.key === isoDate(new Date(c.time)));
    return index < 0 ? [] : [{ index, label: `New commit ${c.revision.slice(0, 10)}${c.branch ? ` on ${c.branch}` : ""}` }];
  }), [commits, days]);
  const activity = useMemo(() => (["successful", "failed", "canceled"] as const).map((k) => ({
    key: k, label: k, color: colors[k]!, data: days.map((d) => d[k]),
  })), [days, colors]);
  const durations = useMemo(() => [
    { key: "median", label: "median", color: t.accent, data: days.map((d) => d.median as number) },
    { key: "p95", label: "95th percentile", color: t.teal, data: days.map((d) => d.p95 as number) },
  ], [days, t]);
  const total = (k: "successful" | "failed" | "canceled") => days.reduce((n, d) => n + d[k], 0);
  return (
    <div className="glodrik-stats-row glodrik-stats-row-wide">
      <ChartCard title="Job activity" link={link} legend={legendOf(activity, [total("successful"), total("failed"), total("canceled")])}>
        <TimeBars label="Finished jobs per day by status; select a bar for its job runs" labels={labels} series={activity}
          marks={marks} height={height} onBarClick={(i, k) => onDay(days[i]!, k)} />
      </ChartCard>
      <ChartCard title="Execution duration" legend={legendOf(durations)}>
        <Lines label="Median and 95th percentile duration per day" labels={labels} series={durations} marks={marks}
          height={height} format={(n) => formatSeconds(n)} />
      </ChartCard>
    </div>
  );
}

/** The tab's charts, Glodrik's own (src/charts): bars and lines over the period's days with new commits marked,
 * playbooks and failure hotspots; a bar opens its job runs on the Job runs tab. */
function ProjectCharts({ scope, st, days, period, template, inventory }: {
  scope: ObjectScope; st?: ProjectStats; days: Day[]; period: { start: number; end: number }; template: string; inventory: string;
}) {
  const page = scope.kind === "project" ? `/projects/${scope.project.id}` : `/templates/${scope.template.id}`;
  const navigate = useNavigate();
  const t = useChartTokens();
  const colors = statusColors(t);
  // The job runs tab with this tab's template and inventory, for a span of time and more filters.
  const runs = useCallback((from: number, to: number, more: Record<string, string> = {}) => {
    const q = new URLSearchParams({ tab: "jobs", from: String(from), to: String(to) });
    if (template !== "all") q.set("template", template);
    if (inventory !== "all") q.set("inventory", inventory);
    for (const [k, v] of Object.entries(more)) q.set(k, v);
    return `${page}?${q}`;
  }, [page, template, inventory]);
  const playbooks = st?.playbooks ?? [];
  const usage = useMemo(() => [
    { key: "other", label: "other runs", color: t.accent, data: playbooks.map((x) => x.runs - x.failed) },
    { key: "failed", label: "failed", color: colors.failed!, data: playbooks.map((x) => x.failed) },
  ], [playbooks, t, colors]);
  const hotspots = st?.hotspots ?? [];
  const failures = useMemo(() => [
    { key: "failed", label: "failed", color: colors.failed!, data: hotspots.map((h) => h.failed) },
  ], [hotspots, colors]);
  return (
    <>
      <ActivityCharts days={days} commits={st?.commits ?? []} link={{ to: runs(period.start, period.end), label: "View job runs" }}
        onDay={(d, status) => navigate(runs(d.start, d.end, status ? { status } : {}))} />
      <div className="glodrik-stats-row">
        <ChartCard title="Playbook usage" legend={legendOf(usage)}>
          {playbooks.length ? (
            <HBars label="Runs per playbook, failed ones apart; select a bar for its job runs"
              categories={playbooks.map((x) => x.playbook ?? "(unknown)")} series={usage}
              onBarClick={(i) => playbooks[i]?.playbook && navigate(runs(period.start, period.end, { q: playbooks[i]!.playbook! }))} />
          ) : <p className="glodrik-muted">No runs in this period.</p>}
        </ChartCard>
        <ChartCard title="Failure hotspots" link={{ to: runs(period.start, period.end, { status: "failed" }), label: "Inspect failures" }}>
          {hotspots.length ? (
            <HBars label={scope.kind === "project" ? "Failed jobs per template and inventory; select a bar for them"
              : "Failed jobs per inventory; select a bar for them"}
              categories={hotspots.map((h) => (scope.kind === "project" ? `${h.template_name} / ` : "") + (h.inventory_name ?? "(inventory gone)"))}
              series={failures}
              onBarClick={(i) => {
                const h = hotspots[i];
                if (!h) return;
                const more: Record<string, string> = { status: "failed" };
                if (h.template_id && scope.kind === "project") more.template = h.template_id;
                if (h.inventory_id) more.inventory = h.inventory_id;
                navigate(runs(period.start, period.end, more));
              }} />
          ) : <p className="glodrik-muted">No failures in this period.</p>}
        </ChartCard>
        {st && <ActivityHeatmap counts={st.heatmap} tz={timeZone()} />}
      </div>
    </>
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
    <section className="glodrik-panel glodrik-kpi" aria-label={title}>
      <div className="glodrik-kpi-title">{title}</div>
      <div className="glodrik-kpi-main">
        <div className="glodrik-kpi-value">{value}</div>
        {trend && <Sparkline values={trend} />}
      </div>
      <div className={`glodrik-kpi-note glodrik-kpi-${tone}`}>{note}</div>
    </section>
  );
}

const signed = (n: number, unit = "") => `${n > 0 ? "+" : n < 0 ? "−" : "±"}${Math.abs(n)}${unit}`;

/** The Statistics tab of a project, or of a template (its jobs, with its project's commits and syncs). */
export function StatsTab({ scope }: { scope: ObjectScope }) {
  const p = scope.project;
  const statsPath = scope.kind === "project" ? `/projects/${scope.project.id}/stats` : `/templates/${scope.template.id}/stats`;
  const [range, setRange] = useState<Range>("30d");
  const [custom, setCustom] = useState(() => ({ from: isoDate(new Date(Date.now() - 30 * DAY)), to: isoDate(new Date()) }));
  const [template, setTemplate] = useState("all");
  const [inventory, setInventory] = useState("all");
  const [branch, setBranch] = useState("all");
  const [ee, setEe] = useState("all");
  // The period: presets end now, rounded up to the minute (so it doesn't change on every render, and the
  // jobs of this minute count).
  const [now] = useState(() => Math.ceil(Date.now() / 60e3) * 60e3);
  const period = useMemo(() => {
    if (range === "custom") {
      const start = new Date(`${custom.from}T00:00:00`).getTime();
      const end = new Date(`${custom.to}T00:00:00`).getTime() + DAY;
      return { start, end };
    }
    const ms = RANGES.find((r) => r.key === range)!.ms;
    return { start: now - ms, end: now };
  }, [range, custom, now]);
  const valid = Number.isFinite(period.start) && Number.isFinite(period.end) && period.start < period.end;

  const params = new URLSearchParams({ start: new Date(period.start).toISOString(), end: new Date(period.end).toISOString() });
  if (template !== "all") params.set("template", template);
  if (inventory !== "all") params.set("inventory", inventory);
  if (branch !== "all") params.set("branch", branch);
  if (ee !== "all") params.set("ee", ee);
  params.set("tz", timeZone());
  const query = params.toString();
  const stats = useLoad((s) => (valid ? api.get<ProjectStats>(`${statsPath}?${query}`, s)
    : Promise.resolve(undefined)), [statsPath, query, valid]);
  const st = stats.data;

  const days = useMemo(() => dayList(st?.days, period.start, period.end), [st, period]);
  const fmtDate = (ms: number) => new Date(ms).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  const label = range === "custom" ? `${Math.round((period.end - period.start) / DAY)} days`
    : RANGES.find((r) => r.key === range)!.label;
  const option = (all: string, list: { value: string; label: string }[], chosen: string) =>
    [{ value: "all", label: all }, ...list, ...(chosen !== "all" && !list.some((o) => o.value === chosen)
      ? [{ value: chosen, label: chosen }] : [])];
  const branchName = (b: string | null) => b ?? `${p?.synced_branch ?? "default branch"} (default)`;
  const sy = st?.syncs;

  return (
    <div className="glodrik-stats">
      <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}
        flexWrap={{ default: "wrap" }} gap={{ default: "gapMd" }}>
        <div>
          <Title headingLevel="h2" size="xl">{scope.kind === "project" ? "Project statistics" : "Template statistics"}</Title>
          <p className="glodrik-muted">
            {scope.kind === "project" ? "Job runs of this project and the health of its syncs."
              : "Jobs of this template, with its project's new commits and the health of its syncs."}
          </p>
        </div>
        <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}>
          <ToggleGroup aria-label="Period">
            {RANGES.map((r) => (
              <ToggleGroupItem key={r.key} text={r.label} isSelected={range === r.key} onChange={() => setRange(r.key)} />
            ))}
            <ToggleGroupItem text="Custom" isSelected={range === "custom"} onChange={() => setRange("custom")} />
          </ToggleGroup>
        </Flex>
      </Flex>

      <Flex className="glodrik-stats-filters" gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}
        flexWrap={{ default: "wrap" }}>
        {scope.kind === "project" && (
          <ChoiceFilter label="Template" value={template} onChange={setTemplate}
            options={option("All", (st?.filters.templates ?? []).map((t) => ({ value: t.id, label: t.name })), template)} />
        )}
        <ChoiceFilter label="Inventory" value={inventory} onChange={setInventory}
          options={option("All", (st?.filters.inventories ?? []).map((i) => ({ value: i.id, label: i.name })), inventory)} />
        <ChoiceFilter label="Branch" value={branch} onChange={setBranch}
          options={option("All", (st?.filters.branches ?? []).map((b) => ({ value: b ?? "default", label: branchName(b) })), branch)} />
        <ChoiceFilter label="Environment" value={ee} onChange={setEe}
          options={option("All", (st?.filters.ee_images ?? []).map((e) => ({ value: e, label: e })), ee)} />
        {range === "custom" && (
          <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}>
            <TextInput type="date" aria-label="From" value={custom.from} className="glodrik-date"
              onChange={(_e, v) => setCustom((c) => ({ ...c, from: v }))} />
            <span className="glodrik-muted">to</span>
            <TextInput type="date" aria-label="To" value={custom.to} className="glodrik-date"
              onChange={(_e, v) => setCustom((c) => ({ ...c, to: v }))} />
          </Flex>
        )}
        <span className="glodrik-muted glodrik-stats-period">
          {valid ? <>{fmtDate(period.start)} – {fmtDate(period.end - 1)} · Compared with the previous {label}</> : "Choose a start before the end"}
        </span>
      </Flex>

      {stats.error && <Alert variant="danger" isInline isPlain title={stats.error} />}

      <div className="glodrik-kpis">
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
          trend={days.map((d) => d.median ?? 0)} />
        <Kpi title="Unique hosts" value={String(st?.hosts.current ?? "–")} compared={st?.hosts ?? { current: null, previous: null }}
          delta={(c, pv) => `${signed(c - pv)} host${Math.abs(c - pv) === 1 ? "" : "s"}`} />
      </div>

      {valid && <ProjectCharts scope={scope} st={st} days={days} period={period} template={template} inventory={inventory} />}

      {p?.kind === "git" && sy && (
        <section className="glodrik-panel glodrik-sync-health" aria-label="Repository sync health">
          <span className="glodrik-sync-health-title"><CodeBranchIcon /> Repository sync health</span>
          <span><strong>{sy.count}</strong> sync{sy.count === 1 ? "" : "s"}</span>
          <span className={sy.successful_percent === 100 ? "glodrik-kpi-good" : sy.successful_percent !== null ? "glodrik-kpi-bad" : ""}>
            {sy.successful_percent !== null ? `${sy.successful_percent.toFixed(1)}% successful` : "none finished"}
          </span>
          <span>Median {sy.median_duration !== null ? formatSeconds(sy.median_duration) : "–"}</span>
          <span className="glodrik-sync-ticks" aria-label="Syncs in the period, oldest first">
            {sy.recent.map((t) => (
              <Tooltip key={t.id} content={`${t.status}, ${new Date(t.created_at).toLocaleString()}`}>
                <Link to={`/jobs/${t.id}`} className={`glodrik-tick glodrik-tick-${t.status}`} aria-label={`Sync ${t.status}`} />
              </Tooltip>
            ))}
          </span>
          {sy.last_failure && (
            <span className="glodrik-muted glodrik-small">
              Last failure: {sy.last_failure_job_id ? <Link to={`/jobs/${sy.last_failure_job_id}`}>{sy.last_failure}</Link> : sy.last_failure}
            </span>
          )}
          <Link to={scope.kind === "project" ? "?tab=jobs&template=sync" : `/projects/${p.id}?tab=jobs&template=sync`}
            className="glodrik-sync-health-link">View sync history</Link>
        </section>
      )}
    </div>
  );
}
