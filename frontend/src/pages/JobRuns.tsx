import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import {
  Alert, Button, Dropdown, DropdownItem, DropdownList, EmptyState, EmptyStateBody, Flex, Label, MenuToggle,
  SearchInput, Select, SelectList, SelectOption, Toolbar, ToolbarContent, ToolbarFilter, ToolbarGroup, ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import CalendarAltIcon from "@patternfly/react-icons/dist/esm/icons/calendar-alt-icon";
import CodeBranchIcon from "@patternfly/react-icons/dist/esm/icons/code-branch-icon";
import DownloadIcon from "@patternfly/react-icons/dist/esm/icons/download-icon";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import OutlinedClockIcon from "@patternfly/react-icons/dist/esm/icons/outlined-clock-icon";
import RedoIcon from "@patternfly/react-icons/dist/esm/icons/redo-icon";
import ServerIcon from "@patternfly/react-icons/dist/esm/icons/server-icon";
import TerminalIcon from "@patternfly/react-icons/dist/esm/icons/terminal-icon";
import StopIcon from "@patternfly/react-icons/dist/esm/icons/stop-icon";
import SyncAltIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import TimesIcon from "@patternfly/react-icons/dist/esm/icons/times-icon";
import UserIcon from "@patternfly/react-icons/dist/esm/icons/user-icon";
import {
  api, download, FINISHED, type HostOutcomes, type Job, type JobRun, type JobRuns, type ProjectStats, type JobTrigger,
  type Project, type RunStatus, type Template,
} from "../api";
import { LiveUpdates } from "../components/LiveUpdates";
import { FilterSelect } from "../components/FilterSelect";
import { DEFAULT_PER_PAGE, PER_PAGE, TableFooter } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { formatDuration, formatTime, TIME_ZONE } from "../components/format";
import { useLoad } from "../components/useLoad";
import { branchLabel } from "../projects";
import { ActivityCharts, dayList } from "../components/ActivityCharts";
import "./job-runs.css";
import { KIND_ICONS, KIND_TONES, toneClass } from "../kindIcons";
import { StatusLabel } from "../components/StatusLabel";

const DAY = 864e5;
const RANGES = [
  { key: "24h", label: "Last 24 hours", ms: DAY },
  { key: "7d", label: "Last 7 days", ms: 7 * DAY },
  { key: "30d", label: "Last 30 days", ms: 30 * DAY },
  { key: "90d", label: "Last 90 days", ms: 90 * DAY },
  { key: "all", label: "All time", ms: 0 },
] as const;
type RangeKey = (typeof RANGES)[number]["key"];
const SORTS = [
  { key: "newest", label: "Newest first" }, { key: "oldest", label: "Oldest first" },
  { key: "longest", label: "Longest first" }, { key: "shortest", label: "Shortest first" },
] as const;
/** How often a jobs list refreshes while live (the page's Live updates shows it). */
export const JOBS_LIVE_MS = 5000;

const STATUS_OPTIONS: { value: RunStatus; label: string }[] = [
  { value: "successful", label: "Successful" }, { value: "failed", label: "Failed" },
  { value: "canceled", label: "Canceled" }, { value: "running", label: "Running" }, { value: "queued", label: "Queued" },
];
const TRIGGER_OPTIONS: { value: JobTrigger; label: string }[] = [
  { value: "manual", label: "User" }, { value: "relaunch", label: "Relaunch" },
  { value: "webhook", label: "Webhook" }, { value: "launch", label: "Before a launch" },
  { value: "project", label: "After a project sync" }, { value: "schedule", label: "Schedule" },
  { value: "external", label: "External" }, { value: "cli", label: "Test run (CLI)" },
];

/** The browser's time zone, for the footer. */

/** "Today, 19:06", "Yesterday, 18:42", "3 Nov, 17:00" (with the year if it isn't this one). */
export function formatStart(iso: string, now = new Date()): string {
  const d = new Date(iso);
  const time = d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(now) - day(d)) / DAY);
  if (diff === 0) return `Today, ${time}`;
  if (diff === 1) return `Yesterday, ${time}`;
  const date = d.toLocaleDateString(undefined, {
    day: "numeric", month: "short", ...(d.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}),
  });
  return `${date}, ${time}`;
}

/** A run's status: the badge, as on the Overview (StatusLabel); why it waits or failed on hover. */
function RunStatusCell({ j }: { j: Job }) {
  const body = <StatusLabel status={j.status} label={j.status === "running" && j.cancel_requested_at ? "canceling" : undefined} />;
  const why = j.error ?? (j.status === "waiting" ? "Waits for its syncs" : null);
  return why ? <Tooltip content={why}><span tabIndex={0}>{body}</span></Tooltip> : body;
}

/** When it started and how long it took, or why it hasn't started. */
function StartedCell({ j, now }: { j: Job; now: number }) {
  if (!j.started_at) {
    const what = j.status === "waiting" ? "Waiting for its syncs" : j.status === "canceled" ? "Canceled before it ran"
      : FINISHED.includes(j.status) ? "Didn't start" : "Waiting for a worker";
    return (
      <div>
        <div>{j.pending_reason
          ? <Tooltip content={<>{j.pending_reason}{j.no_worker_since ? `, since ${formatTime(j.no_worker_since)}` : ""}</>}>
              <span tabIndex={0}>{what}</span></Tooltip>
          : what}</div>
        <div className="glodrik-muted glodrik-small">queued {formatStart(j.created_at)}</div>
      </div>
    );
  }
  const took = formatDuration(j.started_at, j.finished_at, now);
  return (
    <div>
      <Tooltip content={formatTime(j.started_at)}><span tabIndex={0}>{formatStart(j.started_at)}</span></Tooltip>
      <div className="glodrik-muted glodrik-small">{j.finished_at ? took : `${took} elapsed`}</div>
    </div>
  );
}

/** Hosts by worst result: a line of counts and a bar; while it runs, how many are done. */
export function HostsCell({ h, running }: { h: HostOutcomes | null; running: boolean }) {
  if (!h || (!h.total && !h.processed)) return <span className="glodrik-muted">—</span>;
  const total = Math.max(h.total, h.processed, 1);
  const parts: [keyof HostOutcomes, number][] = [["ok", h.ok], ["changed", h.changed], ["failed", h.failed],
    ["unreachable", h.unreachable]];
  const hosts = Math.max(h.total, h.processed);
  const text = `${hosts} host${hosts === 1 ? "" : "s"} · ${h.ok} ok · ${h.changed} changed`;
  const problems = [h.failed && `${h.failed} failed`, h.unreachable && `${h.unreachable} unreachable`].filter(Boolean);
  return (
    <div className="glodrik-hosts">
      <div className="glodrik-small">{text}</div>
      <div className="glodrik-hosts-bar" role="img"
        aria-label={[text, ...problems, ...(running ? [`${h.processed} of ${h.total} hosts processed`] : [])].join(", ")}>
        {parts.map(([k, n]) => n > 0 && <span key={k} className={`glodrik-hosts-${k}`} style={{ width: `${(100 * n) / total}%` }} />)}
      </div>
      {running && h.total > 0 && <div className="glodrik-muted glodrik-tiny">{h.processed} / {h.total} hosts processed</div>}
      {problems.length > 0 && <div className="glodrik-danger-text glodrik-tiny">{problems.join(" · ")}</div>}
    </div>
  );
}

/** What the run is: a template's run (the template icon), a sync (an inventory's in the infrastructure colour), or a
 * run without a template (external, a test run: the job icon), as kindIcons.ts has them. */
function RunIcon({ j }: { j: Job }) {
  const Icon = j.kind === "project_sync" || j.kind === "inventory_sync" ? SyncAltIcon : j.template_id ? KIND_ICONS.template : KIND_ICONS.job;
  const tone = j.kind === "inventory_sync" ? KIND_TONES.inventory : KIND_TONES.job;
  return <Icon className={`glodrik-run-icon ${toneClass(tone)}`} aria-hidden />;
}

/** Who or what started the run. */
function TriggerCell({ j }: { j: Job }) {
  const look: Record<JobTrigger, { icon: React.ReactNode; label: string; help: string }> = {
    manual: { icon: <UserIcon />, label: j.launched_by ?? "Unknown", help: j.kind !== "playbook" ? "Synced by hand" : "Launched by hand" },
    relaunch: { icon: <RedoIcon />, label: j.launched_by ?? "Relaunch", help: "Relaunched" },
    webhook: { icon: <CodeBranchIcon />, label: "Webhook", help: j.launched_by ?? "A push to the repository" },
    launch: { icon: <SyncAltIcon />, label: "Launch", help: `Synced first for a launch${j.launched_by ? ` by ${j.launched_by}` : ""}` },
    project: { icon: <SyncAltIcon />, label: "Project", help: `Synced after its project brought a new commit${j.launched_by ? ` (${j.launched_by})` : ""}` },
    schedule: { icon: <OutlinedClockIcon />, label: j.schedule_name ?? "Schedule", help: `Started by a schedule, with ${j.launched_by ?? "its owner"}'s rights` },
    external: { icon: <ServerIcon />, label: j.launched_by ?? "External", help: "Ran elsewhere and reported by the glodrik.report callback plugin" },
    cli: { icon: <TerminalIcon />, label: j.launched_by ?? "CLI", help: `A test run of a working copy from ${j.external?.controller ?? "the glodrik CLI"}` },
  };
  const t = look[j.trigger] ?? look.manual;
  return (
    <Tooltip content={t.help}>
      <span className="glodrik-trigger" tabIndex={0}>{t.icon}<span>{t.label}</span></span>
    </Tooltip>
  );
}

/** A period of its own in the URL, from a chart's bar or a statistics link: from and to (ms). */
function urlSpan(params: URLSearchParams): { start: number; end: number } | null {
  const from = Number(params.get("from")), to = Number(params.get("to"));
  return params.get("from") && params.get("to") && Number.isFinite(from) && Number.isFinite(to) && from < to
    ? { start: from, end: to } : null;
}

/** The period for the list and the charts (ms; none for all time, which has no charts). now is rounded to
 * the minute, so it doesn't change on every render. */
function period(range: RangeKey, now: number, span: ReturnType<typeof urlSpan>) {
  if (span) {
    return { start: new Date(span.start).toISOString(), end: new Date(span.end).toISOString(), chart: span };
  }
  const r = RANGES.find((x) => x.key === range) ?? RANGES[2];
  // The charts end at the next minute, so the jobs of this one count.
  return r.ms ? { start: new Date(now - r.ms).toISOString(), end: null, chart: { start: now - r.ms, end: now + 60e3 } }
    : { start: null, end: null, chart: null };
}

/** "8 Nov 2026" for one local day (a bar), else "10 Oct 2026 – 9 Nov 2026". */
function spanLabel(span: NonNullable<ReturnType<typeof urlSpan>>): string {
  const fmt = (ms: number) => new Date(ms).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  const oneDay = new Date(span.start).getHours() === 0 && span.end - span.start <= DAY + 3600e3;
  return oneDay ? fmt(span.start) : `${fmt(span.start)} – ${fmt(span.end - 1)}`;
}

/** A filter's values; links from the charts pass "all" (or nothing) for none. */
const listParam = (params: URLSearchParams, key: string) => params.getAll(key).filter((v) => v && v !== "all");
const SPAN_PARAMS = { from: null, to: null };

/** The period the URL chooses for a job runs list (?range=, or ?from= and ?to= from a chart's bar), as the list
 * and its charts use it. now is rounded to the minute. */
export function runsPeriod(params: URLSearchParams, now: number) {
  const range = (RANGES.some((r) => r.key === params.get("range")) ? params.get("range") : "30d") as RangeKey;
  const span = urlSpan(params);
  return { range, span, ...period(range, now, span) };
}

/** Whose runs the list shows: a project's (its syncs and the jobs that ran it), a template's jobs, or a place's
 * of the Jobs page (params: organization and the place, see GET /job-runs; key names it). */
export type RunsScope = ObjectScope | { kind: "place"; key: string; params: Record<string, string> };
/** A project or a template: the scopes with object pages, statistics included. */
export type ObjectScope = { kind: "project"; project: Project } | { kind: "template"; template: Template; project?: Project };

/** The job runs of a scope, with charts, filters and paging. Filters live in the URL, so a filtered list can be
 * linked to. A place's list takes its heading (head) and an extra toolbar item from the page, with the period and
 * Live updates beside the heading, and tells it when it refreshes (onRefresh). An object's tab starts with the
 * charts: its page's header has Live updates (live), and the period is the last 30 days or a chart's span. */
export function JobRunsTab({ scope, head, toolbar, onRefresh, live: pageLive }: {
  scope: RunsScope; head?: React.ReactNode; toolbar?: React.ReactNode; onRefresh?: () => void; live?: boolean;
}) {
  const p = scope.kind === "place" ? undefined : scope.project;
  const key = scope.kind === "project" ? scope.project.id : scope.kind === "template" ? scope.template.id : scope.key;
  const fileName = scope.kind === "project" ? scope.project.name : scope.kind === "template" ? scope.template.name : "jobs";
  const base: Record<string, string> = scope.kind === "project" ? { project: scope.project.id }
    : scope.kind === "template" ? { template: scope.template.id } : scope.params;
  const statsPath = scope.kind === "project" ? `/projects/${key}/stats` : scope.kind === "template" ? `/templates/${key}/stats` : null;
  const defaultBranch = scope.kind === "template" && scope.template.branch ? scope.template.branch : p ? branchLabel(p) : "";
  const [params, setParams] = useSearchParams();
  const status = listParam(params, "status");
  // A template's own tab has no template filter.
  const template = scope.kind !== "template" ? listParam(params, "template") : [];
  // Beside a tree, inventory and trigger go under the run's name (AGENTS.md, "Narrow places").
  const narrow = scope.kind === "place";
  const inventory = listParam(params, "inventory");
  const trigger = listParam(params, "trigger");
  const sort = SORTS.find((s) => s.key === params.get("sort"))?.key ?? "newest";
  const page = Math.max(1, Number(params.get("page")) || 1);
  const perPage = PER_PAGE.includes(Number(params.get("rows"))) ? Number(params.get("rows")) : DEFAULT_PER_PAGE;
  const q = params.get("q") ?? "";
  const [search, setSearch] = useState(q);
  const [ownLive, setLive] = useState(true);
  const live = pageLive ?? ownLive;
  const [now, setNow] = useState(() => Math.floor(Date.now() / 60e3) * 60e3);
  const [clock, setClock] = useState(Date.now());
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [rangeOpen, setRangeOpen] = useState(false);
  const [sortOpen, setSortOpen] = useState(false);

  /** Changes some of the URL's filters; any change but the page goes back to the first page. */
  function update(changes: Record<string, string | string[] | null>) {
    setParams((old) => {
      const next = new URLSearchParams(old);
      for (const [k, v] of Object.entries(changes)) {
        next.delete(k);
        for (const x of v === null ? [] : Array.isArray(v) ? v : [v]) if (x !== "") next.append(k, x);
      }
      if (!("page" in changes)) next.delete("page");
      return next;
    }, { replace: true });
  }
  // The search box updates the URL after a short pause.
  useEffect(() => {
    if (search === q) return;
    const t = setTimeout(() => update({ q: search || null }), 300);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  const { range, span, ...per } = runsPeriod(params, now);
  const query = useMemo(() => {
    const qs = new URLSearchParams({ ...base, sort });
    if (per.start) qs.set("start", per.start);
    if (per.end) qs.set("end", per.end);
    for (const [k, vs] of [["status", status], ["template", template], ["inventory", inventory], ["trigger", trigger]] as const) {
      for (const v of vs) qs.append(k, v);
    }
    if (q) qs.set("q", q);
    return qs;
  }, [key, JSON.stringify(base), sort, per.start, per.end, status.join(), template.join(), inventory.join(), trigger.join(), q]); // eslint-disable-line react-hooks/exhaustive-deps
  const pageQuery = `${query}&limit=${perPage}&offset=${(page - 1) * perPage}`;
  const runs = useLoad((s) => api.get<JobRuns>(`/job-runs?${pageQuery}`, s), [pageQuery]);
  const data = runs.data;
  const items = data?.items ?? [];
  const busy = items.some((j) => !FINISHED.includes(j.status));

  // Live updates: the list every few seconds (newer runs, progress), the period's end with it.
  useEffect(() => {
    if (!live) return;
    const t = setInterval(() => {
      if (document.hidden) return;
      setNow(Math.floor(Date.now() / 60e3) * 60e3);
      runs.reload();
      onRefresh?.();
    }, JOBS_LIVE_MS);
    return () => clearInterval(t);
  }, [live, runs.reload, onRefresh]);
  // Elapsed times of running jobs tick every second.
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => setClock(Date.now()), 1000);
    return () => clearInterval(t);
  }, [busy]);

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      runs.reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }
  const relaunch = (j: Job, revision: "same" | "latest" = "same") =>
    act(() => api.post<Job>(`/jobs/${j.id}/relaunch`, { revision }));
  const cancel = (j: Job) => act(() => api.post<Job>(`/jobs/${j.id}/cancel`, {}));
  const exportCsv = (ids?: string[]) => act(async () => {
    const qs = new URLSearchParams(query);
    for (const id of ids ?? []) qs.append("id", id);
    await download(`/job-runs/export?${qs}`, `job-runs-${fileName.replace(/[^\w.-]+/g, "-")}.csv`);
  });

  const chosen = items.filter((j) => selected.has(j.id));
  const cancelable = chosen.filter((j) => !FINISHED.includes(j.status));
  const allSelected = items.length > 0 && items.every((j) => selected.has(j.id));
  const filtered = !!(status.length || template.length || inventory.length || trigger.length || q);
  const clearFilters = () => {
    setSearch("");
    update({ status: null, template: null, inventory: null, trigger: null, q: null, ...(head ? {} : SPAN_PARAMS) });
  };
  const toggle = (id: string, on: boolean) =>
    setSelected((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n; });

  useListKeys({
    table: "table.glodrik-runs-table", search: "input[aria-label='Find a job']",
    actions: { x: (i) => { const j = items[i]; if (j) toggle(j.id, !selected.has(j.id)); } },
    help: [{ keys: ["x"], label: "Select or unselect the run" }],
  });

  const templateOptions = [
    ...(data?.templates ?? []).map((t) => ({ value: t.id, label: t.name })),
    ...(p ? [{ value: "playbook", label: "Playbook jobs" }] : []),
    ...(p?.kind === "git" ? [{ value: "sync", label: "Project syncs" }] : scope.kind === "place" ? [{ value: "sync", label: "Syncs" }] : []),
    ...(scope.kind === "place" ? [{ value: "external", label: "External runs" }] : []),
  ];
  const inventoryOptions = (data?.inventories ?? []).map((i) => ({ value: i.id, label: i.name }));
  const statusOptions = STATUS_OPTIONS.map((o) => ({ ...o, label: data ? `${o.label} (${data.statuses[o.value]})` : o.label }));
  // The charts show the list's runs (its filters, but the period): syncs and jobs alike (AGENTS.md, "Charts").
  const period = per.chart && new URLSearchParams({ start: new Date(per.chart.start).toISOString(),
                                                    end: new Date(per.chart.end).toISOString(), tz: TIME_ZONE });
  const chartQuery = (() => {
    if (!period) return null;
    const qs = new URLSearchParams(period);
    for (const [k, v] of Object.entries(base)) qs.set(k, v);
    for (const [k, vs] of [["status", status], ["template", template], ["inventory", inventory], ["trigger", trigger]] as const) {
      for (const v of vs) qs.append(k, v);
    }
    if (q) qs.set("q", q);
    return qs.toString();
  })();
  const activity = useLoad((sig) => (chartQuery ? api.get<ProjectStats["days"]>(`/job-runs/activity?${chartQuery}`, sig)
    : Promise.resolve(undefined)), [chartQuery]);
  // A project's or template's new commits, marked on the charts.
  const commitsQuery = statsPath && period ? `${statsPath}?${period}` : null;
  const commits = useLoad((sig) => (commitsQuery ? api.get<ProjectStats>(commitsQuery, sig).then((st) => st.commits)
    : Promise.resolve([] as ProjectStats["commits"])), [commitsQuery]);
  // What the charts count, as the list's Template filter has it.
  const syncs = scope.kind !== "template" && (!template.length || template.includes("sync"));
  const jobs = !template.length || template.some((v) => v !== "sync");
  const chartScope = syncs && jobs ? "Jobs and syncs" : syncs ? "Syncs" : "Jobs";
  const chartDays = useMemo(() => (per.chart ? dayList(activity.data, per.chart.start, per.chart.end) : []),
    [activity.data, per.chart?.start, per.chart?.end]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="glodrik-runs">
      {head && (
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}
          flexWrap={{ default: "wrap" }} gap={{ default: "gapMd" }}>
          {head}
          <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}>
            <Select isOpen={rangeOpen} onOpenChange={setRangeOpen} selected={span ? null : range} popperProps={{ position: "end" }}
              onSelect={(_e, v) => { update({ range: v === "30d" ? null : String(v), ...SPAN_PARAMS }); setRangeOpen(false); }}
              toggle={(ref) => (
                <MenuToggle ref={ref} icon={<CalendarAltIcon />} onClick={() => setRangeOpen((o) => !o)} isExpanded={rangeOpen}>
                  {span ? spanLabel(span) : RANGES.find((r) => r.key === range)!.label}
                </MenuToggle>
              )}>
              <SelectList>{RANGES.map((r) => <SelectOption key={r.key} value={r.key}>{r.label}</SelectOption>)}</SelectList>
            </Select>
            {pageLive === undefined && <LiveUpdates active={live} interval={JOBS_LIVE_MS} onToggle={() => setLive((value) => !value)} />}
          </Flex>
        </Flex>
      )}

      {per.chart && (
        // A bar narrows the list to its day (and status); a day's column to the day.
        <ActivityCharts days={chartDays} commits={commits.data ?? []} height={170} subtitle={chartScope}
          onDay={(d, s) => update({ range: null, from: String(d.start), to: String(d.end), ...(s ? { status: [s] } : {}) })} />
      )}

      {(runs.error || error) && <Alert variant="danger" isInline isPlain title={runs.error ?? error} />}

      <div className="glodrik-panel">
        <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput aria-label="Find a job" placeholder="Find a job…" value={search}
                onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} style={{ minWidth: "18rem" }} />
            </ToolbarItem>
            <ToolbarGroup variant="filter-group">
              <FilterSelect category="Status" options={statusOptions} chosen={status} onChange={(v) => update({ status: v })} />
              {scope.kind !== "template" && (
                <FilterSelect category="Template" options={templateOptions} chosen={template} onChange={(v) => update({ template: v })} />
              )}
              {inventoryOptions.length > 0 && (
                <FilterSelect category="Inventory" options={inventoryOptions} chosen={inventory} onChange={(v) => update({ inventory: v })} />
              )}
              <FilterSelect category="Trigger" options={TRIGGER_OPTIONS} chosen={trigger} onChange={(v) => update({ trigger: v })} />
              {/* An object's tab has no period menu: a chart's span shows as a filter, removed back to 30 days. */}
              {!head && span && (
                <ToolbarFilter categoryName="Period" labels={[{ key: "span", node: spanLabel(span) }]}
                  deleteLabel={() => update(SPAN_PARAMS)} showToolbarItem={false}>{null}</ToolbarFilter>
              )}
            </ToolbarGroup>
            {chosen.length > 0 && (
              <ToolbarGroup>
                <ToolbarItem>
                  <Button variant="secondary" icon={<DownloadIcon />} onClick={() => void exportCsv(chosen.map((j) => j.id))}>
                    Export {chosen.length} selected
                  </Button>
                </ToolbarItem>
                {cancelable.length > 0 && (
                  <ToolbarItem>
                    <Button variant="secondary" isDanger icon={<TimesIcon />}
                      onClick={() => void act(() => Promise.all(cancelable.map((j) => api.post(`/jobs/${j.id}/cancel`, {}))))}>
                      Cancel {cancelable.length}
                    </Button>
                  </ToolbarItem>
                )}
              </ToolbarGroup>
            )}
            <ToolbarGroup align={{ default: "alignEnd" }} alignItems="center">
            {toolbar && <ToolbarItem>{toolbar}</ToolbarItem>}
            <ToolbarItem>
              <Button variant="secondary" icon={<DownloadIcon />} onClick={() => void exportCsv()} isDisabled={!data?.total}>
                Export
              </Button>
            </ToolbarItem>
            <ToolbarItem>
              <Select isOpen={sortOpen} onOpenChange={setSortOpen} selected={sort} popperProps={{ position: "end" }}
                onSelect={(_e, v) => { update({ sort: v === "newest" ? null : String(v) }); setSortOpen(false); }}
                toggle={(ref) => (
                  <MenuToggle ref={ref} onClick={() => setSortOpen((o) => !o)} isExpanded={sortOpen} aria-label="Sort">
                    {SORTS.find((s) => s.key === sort)!.label}
                  </MenuToggle>
                )}>
                <SelectList>{SORTS.map((s) => <SelectOption key={s.key} value={s.key}>{s.label}</SelectOption>)}</SelectList>
              </Select>
            </ToolbarItem>
            </ToolbarGroup>
          </ToolbarContent>
        </Toolbar>
        <Table aria-label="Jobs" variant="compact" className={narrow ? "glodrik-runs-table glodrik-fixed-table" : "glodrik-runs-table"}>
          <Thead>
            <Tr>
              <Th select={{ isSelected: allSelected, onSelect: (_e, on) => setSelected(on ? new Set(items.map((j) => j.id)) : new Set()) }}
                aria-label="Select all on this page" className="glodrik-col-select" />
              <Th modifier="wrap">{narrow ? "Job / inventory" : "Job"}</Th>
              <Th modifier="wrap" className={narrow ? "glodrik-col-run-status" : undefined}>{narrow ? "Status / started" : "Status"}</Th>
              {!narrow && <Th modifier="wrap">Inventory</Th>}
              {!narrow && <Th modifier="wrap">Started / duration</Th>}
              <Th modifier="wrap" className={narrow ? "glodrik-col-hosts" : undefined}>Host outcomes</Th>
              {!narrow && <Th modifier="wrap">Trigger</Th>}
              <Th screenReaderText="Actions" className="glodrik-col-actions" />
            </Tr>
          </Thead>
          <Tbody>
            {items.map((j, i) => (
              <RunRow key={j.id} j={j} index={i} now={clock} defaultBranch={defaultBranch} named={scope.kind !== "project"} narrow={narrow} selected={selected.has(j.id)} onSelect={(on) => toggle(j.id, on)}
                onRelaunch={relaunch} onCancel={cancel} />
            ))}
          </Tbody>
        </Table>
        {data && !items.length && (
          <EmptyState titleText={filtered ? "No job run matches" : "No job runs in this period"} headingLevel="h3" variant="sm">
            <EmptyStateBody>
              {filtered ? <Button variant="link" isInline onClick={clearFilters}>Clear the filters</Button>
                : (range !== "all" || span) && (
                  <Button variant="link" isInline onClick={() => update({ range: "all", ...SPAN_PARAMS })}>Show all time</Button>
                )}
            </EmptyStateBody>
          </EmptyState>
        )}
      </div>
      {data && (
        <TableFooter total={data.total} page={page} perPage={perPage}
          onPage={(n) => update({ page: n === 1 ? null : String(n) })}
          onPerPage={(n) => update({ rows: n === DEFAULT_PER_PAGE ? null : String(n), page: null })} />
      )}
    </div>
  );
}

function RunRow({ j, index, now, defaultBranch, named, narrow, selected, onSelect, onRelaunch, onCancel }: {
  /** Name the project of a sync (outside the project's own list). */
  named: boolean;
  /** Inventory and trigger under the name, values cut to a line. */
  narrow: boolean;
  j: JobRun; index: number; now: number; defaultBranch: string; selected: boolean; onSelect: (on: boolean) => void;
  onRelaunch: (j: Job, revision?: "same" | "latest") => void; onCancel: (j: Job) => void;
}) {
  const [menu, setMenu] = useState(false);
  const navigate = useNavigate();
  const done = FINISHED.includes(j.status);
  const sync = j.kind === "project_sync" || j.kind === "inventory_sync";
  // An external run ran elsewhere: Glodrik can neither stop nor relaunch it. A test run (the CLI's) can be
  // stopped, not relaunched: its working copy is gone.
  const external = j.kind === "external";
  const testRun = j.trigger === "cli";
  const failed = j.status === "failed" || j.status === "error";
  const detail = sync ? j.project_branch ?? defaultBranch : j.playbook;
  const name = j.kind === "project_sync" ? (named ? `Project sync ${j.template_name}` : "Project sync") : j.kind === "inventory_sync" ? `Inventory sync ${j.template_name}`
    : j.template_name;
  return (
    <Tr className={failed ? "glodrik-row-failed" : undefined}>
      <Td select={{ rowIndex: index, isSelected: selected, onSelect: (_e, on) => onSelect(on) }} />
      <Td dataLabel="Job">
        <div className="glodrik-run-row">
          <RunIcon j={j} />
          <div className="glodrik-run-name">
            <Link to={`/jobs/${j.id}`} className={narrow ? "glodrik-ellipsis" : undefined} title={narrow ? name : undefined}>{name}</Link>
            {j.external && <> <Label isCompact color="teal">External</Label></>}
            {testRun && <> <Label isCompact color="grey">Test run</Label></>}
            <div className={narrow ? "glodrik-muted glodrik-small glodrik-ellipsis" : "glodrik-muted glodrik-small"}>
              #{j.number}{detail && <> · {detail}</>}
            </div>
            {narrow && (
              <div className="glodrik-run-more glodrik-small">
                <span title={j.inventory_name ?? undefined}>{j.inventory_name ?? <span className="glodrik-muted">no inventory</span>}</span>
                <TriggerCell j={j} />
              </div>
            )}
          </div>
        </div>
      </Td>
      {narrow ? (
        <Td dataLabel="Status / started" className="glodrik-run-started"><RunStatusCell j={j} /><StartedCell j={j} now={now} /></Td>
      ) : (
        <>
          <Td dataLabel="Status"><RunStatusCell j={j} /></Td>
          <Td dataLabel="Inventory">{j.inventory_name ?? <span className="glodrik-muted">—</span>}</Td>
          <Td dataLabel="Started / duration" className="glodrik-run-started"><StartedCell j={j} now={now} /></Td>
        </>
      )}
      <Td dataLabel="Host outcomes"><HostsCell h={j.hosts} running={j.status === "running"} /></Td>
      {!narrow && <Td dataLabel="Trigger"><TriggerCell j={j} /></Td>}
      <Td dataLabel="Actions" isActionCell className="glodrik-row-action glodrik-run-actions">
        <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }} justifyContent={{ default: "justifyContentFlexEnd" }}>
          {external ? null : j.status === "running" ? (
            <Tooltip content={j.cancel_requested_at ? "Canceling" : "Stop"}>
              <Button variant="secondary" size="sm" className="glodrik-run-stop" aria-label={`Stop #${j.number}`}
                icon={<StopIcon />} isDisabled={!!j.cancel_requested_at} onClick={() => onCancel(j)} />
            </Tooltip>
          ) : !done ? (
            <Tooltip content="Cancel"><Button variant="secondary" size="sm" aria-label={`Cancel #${j.number}`}
              icon={<TimesIcon />} onClick={() => onCancel(j)} /></Tooltip>
          ) : testRun ? null : (
            <Tooltip content={sync ? "Sync again" : "Relaunch with the same commit"}>
              <Button variant="secondary" size="sm" aria-label={`Relaunch #${j.number}`} icon={<RedoIcon />}
                onClick={() => onRelaunch(j)} />
            </Tooltip>
          )}
          <Dropdown isOpen={menu} onOpenChange={setMenu} popperProps={{ position: "end" }}
            toggle={(ref) => (
              <MenuToggle ref={ref} variant="plain" aria-label={`More for #${j.number}`} isExpanded={menu}
                onClick={() => setMenu((o) => !o)}><EllipsisVIcon /></MenuToggle>
            )}>
            <DropdownList>
              <DropdownItem onClick={() => navigate(`/jobs/${j.id}`)}>Output and host results</DropdownItem>
              {done && !sync && !external && !testRun && <DropdownItem onClick={() => { setMenu(false); onRelaunch(j, "same"); }}>Relaunch with the same commit</DropdownItem>}
              {done && !sync && !external && !testRun && j.project_revision && (
                <DropdownItem onClick={() => { setMenu(false); onRelaunch(j, "latest"); }}>Relaunch with the latest commit</DropdownItem>
              )}
              {done && sync && <DropdownItem onClick={() => { setMenu(false); onRelaunch(j); }}>Sync again</DropdownItem>}
              {!done && !external && <DropdownItem isDanger onClick={() => { setMenu(false); onCancel(j); }}>{j.status === "running" ? "Stop" : "Cancel"}</DropdownItem>}
              <DropdownItem onClick={() => { setMenu(false); void navigator.clipboard?.writeText(`${location.origin}/jobs/${j.id}`); }}>
                Copy link
              </DropdownItem>
            </DropdownList>
          </Dropdown>
        </Flex>
      </Td>
    </Tr>
  );
}
