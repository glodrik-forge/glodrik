// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  MenuToggle,
  SearchInput,
  Select,
  SelectList,
  SelectOption,
  Toolbar,
  ToolbarContent,
  ToolbarFilter,
  ToolbarGroup,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import BanIcon from "@patternfly/react-icons/dist/esm/icons/ban-icon";
import CalendarAltIcon from "@patternfly/react-icons/dist/esm/icons/calendar-alt-icon";
import CodeBranchIcon from "@patternfly/react-icons/dist/esm/icons/code-branch-icon";
import ColumnsIcon from "@patternfly/react-icons/dist/esm/icons/columns-icon";
import DesktopIcon from "@patternfly/react-icons/dist/esm/icons/desktop-icon";
import DownloadIcon from "@patternfly/react-icons/dist/esm/icons/download-icon";
import OutlinedClockIcon from "@patternfly/react-icons/dist/esm/icons/outlined-clock-icon";
import RedoIcon from "@patternfly/react-icons/dist/esm/icons/redo-icon";
import ServerIcon from "@patternfly/react-icons/dist/esm/icons/server-icon";
import StopIcon from "@patternfly/react-icons/dist/esm/icons/stop-icon";
import SyncAltIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import TerminalIcon from "@patternfly/react-icons/dist/esm/icons/terminal-icon";
import UserIcon from "@patternfly/react-icons/dist/esm/icons/user-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { Fragment, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import {
  api,
  type Credential,
  download,
  type ExecutionEnvironment,
  FINISHED,
  type HostOutcomes,
  type Inventory,
  type Job,
  type JobRun,
  type JobRuns,
  type JobTrigger,
  type Notifier,
  type Project,
  type ProjectStats,
  type RunStatus,
  type Template,
} from "../api";
import { ActivityCharts, dayList } from "../components/ActivityCharts";
import { FilterSelect } from "../components/FilterSelect";
import {
  formatClock,
  formatDate,
  formatDuration,
  formatTime,
  TIME_ZONE,
} from "../components/format";
import { DEFAULT_PER_PAGE, PER_PAGE, TableFooter } from "../components/TableFooter";
import { useLatest } from "../components/useLatest";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { sortHeader } from "../components/useSort";
import { branchLabel } from "../projects";
import "./job-runs.css";
import { CancelJobsModal } from "../components/CancelJobsModal";
import { useRelaunch } from "../components/CredentialSecrets";
import { RowActions } from "../components/RowActions";
import { StatusLabel } from "../components/StatusLabel";
import { runIcon, toneClass } from "../kindIcons";
import { runsFor } from "../launchedBy";

const DAY = 864e5;
const RANGES = [
  { key: "24h", label: "Last 24 hours", ms: DAY },
  { key: "7d", label: "Last 7 days", ms: 7 * DAY },
  { key: "30d", label: "Last 30 days", ms: 30 * DAY },
  { key: "90d", label: "Last 90 days", ms: 90 * DAY },
  { key: "all", label: "All time", ms: 0 },
] as const;
type RangeKey = (typeof RANGES)[number]["key"];
/** The columns the API sorts runs by; newest first unless a header says otherwise. */
const SORTS = ["job", "status", "inventory", "started", "hosts", "trigger"];
/** How often a jobs list refreshes while live (the page's Live updates shows it). */
export const JOBS_LIVE_MS = 5000;

const STATUS_OPTIONS: { value: RunStatus; label: string }[] = [
  { value: "successful", label: "Successful" },
  { value: "failed", label: "Failed" },
  { value: "error", label: "Error" },
  { value: "canceled", label: "Canceled" },
  { value: "running", label: "Running" },
  { value: "queued", label: "Queued" },
];
const TRIGGER_OPTIONS: { value: JobTrigger; label: string }[] = [
  { value: "manual", label: "User" },
  { value: "relaunch", label: "Relaunch" },
  { value: "webhook", label: "Webhook" },
  { value: "host_request", label: "Host request" },
  { value: "launch", label: "Before a launch" },
  { value: "project", label: "After a project sync" },
  { value: "schedule", label: "Schedule" },
  { value: "external", label: "External" },
  { value: "cli", label: "Test run (CLI)" },
];

/** The browser's time zone, for the footer. */

/** "Today, 19:06", "Yesterday, 18:42", "Nov-03, 17:00" (with the year if it isn't this one). */
export function formatStart(iso: string, now = new Date()): string {
  const d = new Date(iso);
  const time = formatClock(d);
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(now) - day(d)) / DAY);
  if (diff === 0) return `Today, ${time}`;
  if (diff === 1) return `Yesterday, ${time}`;
  const date = formatDate(d, { year: d.getFullYear() !== now.getFullYear() });
  return `${date}, ${time}`;
}

/** What a waiting run waits for: a test run for the CLI's upload, others for their syncs. */
const waitsFor = (j: Job) => (j.trigger === "cli" ? "the upload" : "its syncs");

/** A run's status: the badge, as on the Overview (StatusLabel); why it waits or failed on hover. */
function RunStatusCell({ j }: { j: Job }) {
  const body = (
    <StatusLabel
      status={j.status}
      label={j.status === "running" && j.cancel_requested_at ? "canceling" : undefined}
    />
  );
  const why = j.error ?? (j.status === "waiting" ? `Waits for ${waitsFor(j)}` : null);
  return why ? (
    <Tooltip content={why}>
      <span tabIndex={0}>{body}</span>
    </Tooltip>
  ) : (
    body
  );
}

/** When it started and how long it took, or why it hasn't started. */
function StartedCell({ j, now }: { j: Job; now: number }) {
  if (!j.started_at) {
    const what =
      j.status === "waiting"
        ? `Waiting for ${waitsFor(j)}`
        : j.status === "canceled"
          ? "Canceled before it ran"
          : FINISHED.includes(j.status)
            ? "Didn't start"
            : "Waiting for a worker";
    return (
      <div>
        <div>
          {j.pending_reason ? (
            <Tooltip
              content={
                <>
                  {j.pending_reason}
                  {j.no_worker_since ? `, since ${formatTime(j.no_worker_since)}` : ""}
                </>
              }
            >
              <span tabIndex={0}>{what}</span>
            </Tooltip>
          ) : (
            what
          )}
        </div>
        <div className="glodrik-muted glodrik-small">queued {formatStart(j.created_at)}</div>
      </div>
    );
  }
  const took = formatDuration(j.started_at, j.finished_at, now);
  return (
    <div>
      <Tooltip content={formatTime(j.started_at)}>
        <span tabIndex={0}>{formatStart(j.started_at)}</span>
      </Tooltip>
      <div className="glodrik-muted glodrik-small">{j.finished_at ? took : `${took} elapsed`}</div>
    </div>
  );
}

/** Hosts by worst result: a line of counts and a bar; while it runs, how many are done. */
export function HostsCell({ h, running }: { h: HostOutcomes | null; running: boolean }) {
  if (!h || (!h.total && !h.processed)) return <span className="glodrik-muted">—</span>;
  const total = Math.max(h.total, h.processed, 1);
  const parts: [keyof HostOutcomes, number][] = [
    ["ok", h.ok],
    ["changed", h.changed],
    ["failed", h.failed],
    ["unreachable", h.unreachable],
  ];
  const hosts = Math.max(h.total, h.processed);
  const text = `${hosts} host${hosts === 1 ? "" : "s"} · ${h.ok} ok · ${h.changed} changed`;
  const problems = [
    h.failed && `${h.failed} failed`,
    h.unreachable && `${h.unreachable} unreachable`,
  ].filter(Boolean);
  return (
    <div className="glodrik-hosts">
      <div className="glodrik-small">{text}</div>
      <div
        className="glodrik-hosts-bar"
        role="img"
        aria-label={[
          text,
          ...problems,
          ...(running ? [`${h.processed} of ${h.total} hosts processed`] : []),
        ].join(", ")}
      >
        {parts.map(
          ([k, n]) =>
            n > 0 && (
              <span
                key={k}
                className={`glodrik-hosts-${k}`}
                style={{ width: `${(100 * n) / total}%` }}
              />
            ),
        )}
      </div>
      {running && h.total > 0 && (
        <div className="glodrik-muted glodrik-tiny">
          {h.processed} / {h.total} hosts processed
        </div>
      )}
      {problems.length > 0 && (
        <div className="glodrik-danger-text glodrik-tiny">{problems.join(" · ")}</div>
      )}
    </div>
  );
}

function ScrollX({ children }: { children: React.ReactNode }) {
  return <div className="glodrik-scroll-x">{children}</div>;
}

/** What the run is, as its page's heading shows it (runIcon): a sync, or a job. */
function RunIcon({ j }: { j: Job }) {
  const { Icon, tone } = runIcon(j);
  return <Icon className={`glodrik-run-icon ${toneClass(tone)}`} aria-hidden />;
}

/** Who or what started the run. */
function TriggerCell({ j }: { j: Job }) {
  const look: Record<JobTrigger, { icon: React.ReactNode; label: string; help: string }> = {
    manual: {
      icon: <UserIcon />,
      label: j.launched_by ?? "Unknown",
      help: j.kind !== "playbook" ? "Synced by hand" : "Launched by hand",
    },
    relaunch: { icon: <RedoIcon />, label: j.launched_by ?? "Relaunch", help: "Relaunched" },
    webhook: {
      icon: <CodeBranchIcon />,
      label: "Webhook",
      help: j.launched_by ?? "A push to the repository",
    },
    host_request: {
      icon: <DesktopIcon />,
      label: j.host_request?.host ?? "Host request",
      help: `A host asked for a run of itself${runsFor(j)}`,
    },
    launch: {
      icon: <SyncAltIcon />,
      label: "Launch",
      help: `Synced first for a launch${j.launched_by ? ` by ${j.launched_by}` : ""}`,
    },
    project: {
      icon: <SyncAltIcon />,
      label: "Project",
      help: `Synced after its project brought a new commit${j.launched_by ? ` (${j.launched_by})` : ""}`,
    },
    schedule: {
      icon: <OutlinedClockIcon />,
      label: j.schedule_name ?? "Schedule",
      help: `Started by a schedule${runsFor(j)}`,
    },
    external: {
      icon: <ServerIcon />,
      label: j.launched_by ?? "External",
      help: "Ran elsewhere and reported by the glodrik.report callback plugin",
    },
    cli: {
      icon: <TerminalIcon />,
      label: j.launched_by ?? "CLI",
      help: `A test run of a working copy from ${j.external?.controller ?? "the glodrik CLI"}`,
    },
  };
  const t = look[j.trigger] ?? look.manual;
  return (
    <Tooltip content={t.help}>
      <span className="glodrik-trigger" tabIndex={0}>
        {t.icon}
        <span>{t.label}</span>
      </span>
    </Tooltip>
  );
}

/** A period of its own in the URL, from a chart's bar or a statistics link: from and to (ms). */
function urlSpan(params: URLSearchParams): { start: number; end: number } | null {
  const from = Number(params.get("from")),
    to = Number(params.get("to"));
  return params.get("from") &&
    params.get("to") &&
    Number.isFinite(from) &&
    Number.isFinite(to) &&
    from < to
    ? { start: from, end: to }
    : null;
}

/** The period for the list and the charts (ms; none for all time, which has no charts). now is rounded to
 * the minute, so it doesn't change on every render. */
function period(range: RangeKey, now: number, span: ReturnType<typeof urlSpan>) {
  if (span) {
    return {
      start: new Date(span.start).toISOString(),
      end: new Date(span.end).toISOString(),
      chart: span,
    };
  }
  const r = RANGES.find((x) => x.key === range) ?? RANGES[2];
  // The charts end at the next minute, so the jobs of this one count.
  return r.ms
    ? {
        start: new Date(now - r.ms).toISOString(),
        end: null,
        chart: { start: now - r.ms, end: now + 60e3 },
      }
    : { start: null, end: null, chart: null };
}

/** "2026-11-08" for one local day (a bar), else "2026-10-10 – 2026-11-09". */
function spanLabel(span: NonNullable<ReturnType<typeof urlSpan>>): string {
  const fmt = (ms: number) => formatDate(ms);
  const oneDay = new Date(span.start).getHours() === 0 && span.end - span.start <= DAY + 3600e3;
  return oneDay ? fmt(span.start) : `${fmt(span.start)} – ${fmt(span.end - 1)}`;
}

/** A filter's values; links from the charts pass "all" (or nothing) for none. */
const listParam = (params: URLSearchParams, key: string) =>
  params.getAll(key).filter((v) => v && v !== "all");
const SPAN_PARAMS = { from: null, to: null };

/** The period the URL chooses for a job runs list (?range=, or ?from= and ?to= from a chart's bar), as the list
 * and its charts use it. now is rounded to the minute. */
export function runsPeriod(params: URLSearchParams, now: number) {
  const range = (
    RANGES.some((r) => r.key === params.get("range")) ? params.get("range") : "30d"
  ) as RangeKey;
  const span = urlSpan(params);
  return { range, span, ...period(range, now, span) };
}

/** The Jobs page's period (?range=, or a chart's span shown as its label), in the page's header. */
export function RunsPeriodSelect() {
  const [params, setParams] = useSearchParams();
  const [open, setOpen] = useState(false);
  const { range, span } = runsPeriod(params, Math.floor(Date.now() / 60e3) * 60e3);
  const choose = (v: string) =>
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
        for (const k of ["range", "from", "to", "page"]) next.delete(k);
        if (v !== "30d") next.set("range", v);
        return next;
      },
      { replace: true },
    );
  return (
    <Select
      isOpen={open}
      onOpenChange={setOpen}
      selected={span ? null : range}
      popperProps={{ position: "end" }}
      onSelect={(_e, v) => {
        choose(String(v));
        setOpen(false);
      }}
      toggle={(ref) => (
        <MenuToggle
          ref={ref}
          icon={<CalendarAltIcon />}
          onClick={() => setOpen((o) => !o)}
          isExpanded={open}
          aria-label="Period"
        >
          {span ? spanLabel(span) : RANGES.find((x) => x.key === range)!.label}
        </MenuToggle>
      )}
    >
      <SelectList>
        {RANGES.map((x) => (
          <SelectOption key={x.key} value={x.key}>
            {x.label}
          </SelectOption>
        ))}
      </SelectList>
    </Select>
  );
}

/** Whose runs the list shows: a project's (its syncs and the jobs that ran it), a template's jobs, a credential's
 * (the jobs and syncs given it), an execution environment's (those that ran in it), a notifier's (those that ran with
 * it attached), or a place's of the Jobs page (params: organization and the place, see
 * GET /job-runs; key names it). */
export type RunsScope =
  | ObjectScope
  | { kind: "credential"; credential: Credential }
  | { kind: "environment"; environment: ExecutionEnvironment }
  | { kind: "notifier"; notifier: Notifier }
  | { kind: "place"; key: string; params: Record<string, string> };
/** A project, a template or an inventory: the scopes with object pages, statistics included. */
export type ObjectScope =
  | { kind: "project"; project: Project }
  | { kind: "template"; template: Template; project?: Project }
  | { kind: "inventory"; inventory: Inventory };

/** The job runs of a scope, with charts, filters and paging. Filters live in the URL, so a filtered list can be
 * linked to. It starts with the charts; Live updates is in the page's header (live). An object's tab's period is
 * the last 30 days or a chart's span (a removable Period filter); a place's (the Jobs page) is the page's
 * RunsPeriodSelect. The Jobs page frames the list with its folder tree (frame: the toolbar and the table, put in
 * its explorer panel), adds toolbar items before the search (toolbarStart) and at its end (toolbar), and hears when
 * it refreshes (onRefresh). */
export function JobRunsTab({
  scope,
  frame,
  toolbarStart,
  toolbar,
  onRefresh,
  live = true,
}: {
  scope: RunsScope;
  frame?: (list: React.ReactNode) => React.ReactNode;
  toolbarStart?: React.ReactNode;
  toolbar?: React.ReactNode;
  onRefresh?: () => void;
  live?: boolean;
}) {
  const place = scope.kind === "place";
  const p = scope.kind === "project" || scope.kind === "template" ? scope.project : undefined;
  const key =
    scope.kind === "project"
      ? scope.project.id
      : scope.kind === "template"
        ? scope.template.id
        : scope.kind === "inventory"
          ? scope.inventory.id
          : scope.kind === "credential"
            ? scope.credential.id
            : scope.kind === "environment"
              ? scope.environment.id
              : scope.kind === "notifier"
                ? scope.notifier.id
                : scope.key;
  const fileName =
    scope.kind === "project"
      ? scope.project.name
      : scope.kind === "template"
        ? scope.template.name
        : scope.kind === "inventory"
          ? scope.inventory.name
          : scope.kind === "credential"
            ? scope.credential.name
            : scope.kind === "environment"
              ? scope.environment.name
              : scope.kind === "notifier"
                ? scope.notifier.name
                : "jobs";
  const base: Record<string, string> =
    scope.kind === "project"
      ? { project: scope.project.id }
      : scope.kind === "template"
        ? { template: scope.template.id }
        : scope.kind === "inventory"
          ? { in_inventory: scope.inventory.id }
          : scope.kind === "credential"
            ? { credential: scope.credential.id }
            : scope.kind === "environment"
              ? { environment: scope.environment.id }
              : scope.kind === "notifier"
                ? { notifier: scope.notifier.id }
                : scope.params;
  const statsPath =
    scope.kind === "project"
      ? `/projects/${key}/stats`
      : scope.kind === "template"
        ? `/templates/${key}/stats`
        : null;
  const defaultBranch =
    scope.kind === "template" && scope.template.branch
      ? scope.template.branch
      : p
        ? branchLabel(p)
        : "";
  const [params, setParams] = useSearchParams();
  const status = listParam(params, "status");
  // A template's own tab has no template filter.
  const template = scope.kind !== "template" ? listParam(params, "template") : [];
  // Beside a tree, inventory and trigger go under the run's name (AGENTS.md, "Narrow places").
  const narrow = scope.kind === "place";
  // An inventory's own tab has no inventory filter.
  const inventory = scope.kind !== "inventory" ? listParam(params, "inventory") : [];
  const trigger = listParam(params, "trigger");
  const sort = {
    key: SORTS.find((k) => k === params.get("sort")) ?? "started",
    dir: params.get("dir") === "asc" ? "asc" : "desc",
  } as const;
  const newest = (by: { key: string; dir: string }) => by.key === "started" && by.dir === "desc";
  const th = sortHeader(SORTS, sort, (by) =>
    update({ sort: newest(by) ? null : by.key, dir: newest(by) ? null : by.dir }),
  );
  const page = Math.max(1, Number(params.get("page")) || 1);
  const perPage = PER_PAGE.includes(Number(params.get("rows")))
    ? Number(params.get("rows"))
    : DEFAULT_PER_PAGE;
  const q = params.get("q") ?? "";
  const [search, setSearch] = useState(q);
  const [now, setNow] = useState(() => Math.floor(Date.now() / 60e3) * 60e3);
  const [clock, setClock] = useState(Date.now());
  const navigate = useNavigate();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [canceling, setCanceling] = useState<Job[] | null>(null);

  /** Changes some of the URL's filters; any change but the page goes back to the first page. */
  function update(changes: Record<string, string | string[] | null>) {
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
        for (const [k, v] of Object.entries(changes)) {
          next.delete(k);
          for (const x of v === null ? [] : Array.isArray(v) ? v : [v])
            if (x !== "") next.append(k, x);
        }
        if (!("page" in changes)) next.delete("page");
        return next;
      },
      { replace: true },
    );
  }
  // The search box updates the URL after a short pause.
  const latestUpdate = useLatest(update);
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  useEffect(() => {
    if (search === q) return;
    const t = setTimeout(() => latestUpdate.current({ q: search || null }), 300);
    return () => clearTimeout(t);
  }, [search]);

  const { range, span, ...per } = runsPeriod(params, now);
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  const query = useMemo(() => {
    const qs = new URLSearchParams({ ...base, sort: sort.key, dir: sort.dir });
    if (per.start) qs.set("start", per.start);
    if (per.end) qs.set("end", per.end);
    for (const [k, vs] of [
      ["status", status],
      ["template", template],
      ["inventory", inventory],
      ["trigger", trigger],
    ] as const) {
      for (const v of vs) qs.append(k, v);
    }
    if (q) qs.set("q", q);
    return qs;
  }, [
    key,
    JSON.stringify(base),
    sort.key,
    sort.dir,
    per.start,
    per.end,
    status.join(),
    template.join(),
    inventory.join(),
    trigger.join(),
    q,
  ]);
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
  const relauncher = useRelaunch(() => runs.reload(), setError);
  const relaunch = (j: Job, revision: "same" | "latest" = "same") => {
    setError(null);
    void relauncher.relaunch(j, { revision });
  };
  const exportCsv = (ids?: string[]) =>
    act(async () => {
      const qs = new URLSearchParams(query);
      for (const id of ids ?? []) qs.append("id", id);
      await download(
        `/job-runs/export?${qs}`,
        `job-runs-${fileName.replace(/[^\w.-]+/g, "-")}.csv`,
      );
    });

  const chosen = items.filter((j) => selected.has(j.id));
  // Two runs chosen: compare them, the earlier one first.
  const pair = chosen.length === 2 ? [...chosen].sort((x, y) => x.number - y.number) : null;
  const cancelable = chosen.filter((j) => !FINISHED.includes(j.status));
  const allSelected = items.length > 0 && items.every((j) => selected.has(j.id));
  const filtered = !!(status.length || template.length || inventory.length || trigger.length || q);
  const clearFilters = () => {
    setSearch("");
    update({
      status: null,
      template: null,
      inventory: null,
      trigger: null,
      q: null,
      ...(place ? {} : SPAN_PARAMS),
    });
  };
  const toggle = (id: string, on: boolean) =>
    setSelected((s) => {
      const n = new Set(s);
      if (on) n.add(id);
      else n.delete(id);
      return n;
    });

  useListKeys({
    table: "table.glodrik-runs-table",
    search: "input[aria-label='Find a job']",
    actions: {
      x: (i) => {
        const j = items[i];
        if (j) toggle(j.id, !selected.has(j.id));
      },
    },
    help: [{ keys: ["x"], label: "Select or unselect the run" }],
  });

  const templateOptions = [
    ...(data?.templates ?? []).map((t) => ({ value: t.id, label: t.name })),
    ...(p ? [{ value: "playbook", label: "Playbook jobs" }] : []),
    ...(scope.kind === "inventory" && scope.inventory.sources.length
      ? [
          { value: "playbook", label: "Playbook jobs" },
          { value: "sync", label: "Source syncs" },
        ]
      : []),
    ...(p?.kind === "git"
      ? [{ value: "sync", label: "Project syncs" }]
      : ["place", "credential", "environment", "notifier"].includes(scope.kind)
        ? [{ value: "sync", label: "Syncs" }]
        : []),
    ...(scope.kind === "place" ? [{ value: "external", label: "External runs" }] : []),
  ];
  const inventoryOptions = (data?.inventories ?? []).map((i) => ({ value: i.id, label: i.name }));
  const statusOptions = STATUS_OPTIONS.map((o) => ({
    ...o,
    label: data ? `${o.label} (${data.statuses[o.value]})` : o.label,
  }));
  // The charts show the list's runs (its filters, but the period): syncs and jobs alike (AGENTS.md, "Charts").
  const period =
    per.chart &&
    new URLSearchParams({
      start: new Date(per.chart.start).toISOString(),
      end: new Date(per.chart.end).toISOString(),
      tz: TIME_ZONE,
    });
  const chartQuery = (() => {
    if (!period) return null;
    const qs = new URLSearchParams(period);
    for (const [k, v] of Object.entries(base)) qs.set(k, v);
    for (const [k, vs] of [
      ["status", status],
      ["template", template],
      ["inventory", inventory],
      ["trigger", trigger],
    ] as const) {
      for (const v of vs) qs.append(k, v);
    }
    if (q) qs.set("q", q);
    return qs.toString();
  })();
  const activity = useLoad(
    (sig) =>
      chartQuery
        ? api.get<ProjectStats["days"]>(`/job-runs/activity?${chartQuery}`, sig)
        : Promise.resolve(undefined),
    [chartQuery],
  );
  // A project's or template's new commits, marked on the charts.
  const commitsQuery = statsPath && period ? `${statsPath}?${period}` : null;
  const commits = useLoad(
    (sig) =>
      commitsQuery
        ? api.get<ProjectStats>(commitsQuery, sig).then((st) => st.commits)
        : Promise.resolve([] as ProjectStats["commits"]),
    [commitsQuery],
  );
  // What the charts count, as the list's Template filter has it.
  const syncs =
    scope.kind !== "template" &&
    (scope.kind !== "inventory" || scope.inventory.sources.length > 0) &&
    (!template.length || template.includes("sync"));
  const jobs = !template.length || template.some((v) => v !== "sync");
  const chartScope = syncs && jobs ? "Jobs and syncs" : syncs ? "Syncs" : "Jobs";
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  const chartDays = useMemo(
    () => (per.chart ? dayList(activity.data, per.chart.start, per.chart.end) : []),
    [activity.data, per.chart?.start, per.chart?.end],
  );

  // Beside the tree the table may scroll sideways (AGENTS.md, "Narrow places"); in a tab it's the panel's own.
  const TableWrap = frame ? ScrollX : Fragment;
  const list = (
    <>
      <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
        <ToolbarContent>
          {toolbarStart && <ToolbarItem>{toolbarStart}</ToolbarItem>}
          <ToolbarItem>
            <SearchInput
              aria-label="Find a job"
              placeholder="Find a job…"
              value={search}
              onChange={(_e, v) => setSearch(v)}
              onClear={() => setSearch("")}
            />
          </ToolbarItem>
          <ToolbarGroup variant="filter-group">
            <FilterSelect
              category="Status"
              options={statusOptions}
              chosen={status}
              onChange={(v) => update({ status: v })}
            />
            {scope.kind !== "template" && (
              <FilterSelect
                category="Template"
                options={templateOptions}
                chosen={template}
                onChange={(v) => update({ template: v })}
              />
            )}
            {scope.kind !== "inventory" && inventoryOptions.length > 0 && (
              <FilterSelect
                category="Inventory"
                options={inventoryOptions}
                chosen={inventory}
                onChange={(v) => update({ inventory: v })}
              />
            )}
            <FilterSelect
              category="Trigger"
              options={TRIGGER_OPTIONS}
              chosen={trigger}
              onChange={(v) => update({ trigger: v })}
            />
            {/* An object's tab has no period menu: a chart's span shows as a filter, removed back to 30 days. */}
            {!place && span && (
              <ToolbarFilter
                categoryName="Period"
                labels={[{ key: "span", node: spanLabel(span) }]}
                deleteLabel={() => update(SPAN_PARAMS)}
                showToolbarItem={false}
              >
                {null}
              </ToolbarFilter>
            )}
          </ToolbarGroup>
          {chosen.length > 0 && (
            <ToolbarGroup>
              <ToolbarItem>
                <Button
                  variant="secondary"
                  icon={<DownloadIcon />}
                  onClick={() => void exportCsv(chosen.map((j) => j.id))}
                >
                  Export {chosen.length}
                </Button>
              </ToolbarItem>
              {pair && (
                <ToolbarItem>
                  <Button
                    variant="secondary"
                    icon={<ColumnsIcon />}
                    onClick={() =>
                      navigate(
                        `/jobs/compare?${new URLSearchParams({ a: pair[0].id, b: pair[1].id })}`,
                      )
                    }
                  >
                    Compare
                  </Button>
                </ToolbarItem>
              )}
              {cancelable.length > 0 && (
                <ToolbarItem>
                  <Button
                    variant="secondary"
                    isDanger
                    icon={<BanIcon />}
                    onClick={() => setCanceling(cancelable)}
                  >
                    Cancel {cancelable.length}
                  </Button>
                </ToolbarItem>
              )}
            </ToolbarGroup>
          )}
          <ToolbarGroup align={{ default: "alignEnd" }} alignItems="center">
            {toolbar && <ToolbarItem>{toolbar}</ToolbarItem>}
            <ToolbarItem>
              <Tooltip content="Export as CSV">
                <Button
                  variant="plain"
                  icon={<DownloadIcon />}
                  aria-label="Export"
                  onClick={() => void exportCsv()}
                  isAriaDisabled={!data?.total}
                />
              </Tooltip>
            </ToolbarItem>
          </ToolbarGroup>
        </ToolbarContent>
      </Toolbar>
      <TableWrap>
        <Table
          aria-label="Jobs"
          variant="compact"
          className={narrow ? "glodrik-runs-table glodrik-fixed-table" : "glodrik-runs-table"}
        >
          <Thead>
            <Tr>
              <Th
                select={{
                  isSelected: allSelected,
                  onSelect: (_e, on) =>
                    setSelected(on ? new Set(items.map((j) => j.id)) : new Set()),
                }}
                aria-label="Select all on this page"
                className="glodrik-col-select"
              />
              <Th sort={th("job")} modifier="wrap">
                {narrow ? "Job / inventory" : "Job"}
              </Th>
              <Th
                sort={th("status")}
                modifier="wrap"
                className={narrow ? "glodrik-col-run-status" : undefined}
              >
                {narrow ? "Status / started" : "Status"}
              </Th>
              {!narrow && scope.kind !== "inventory" && (
                <Th sort={th("inventory")} modifier="wrap">
                  Inventory
                </Th>
              )}
              {!narrow && (
                <Th sort={th("started")} modifier="wrap">
                  Started / duration
                </Th>
              )}
              <Th
                sort={th("hosts")}
                modifier="wrap"
                className={narrow ? "glodrik-col-hosts" : undefined}
              >
                Host outcomes
              </Th>
              {!narrow && (
                <Th sort={th("trigger")} modifier="wrap">
                  Trigger
                </Th>
              )}
              <Th screenReaderText="Actions" className="glodrik-col-actions" />
            </Tr>
          </Thead>
          <Tbody>
            {items.map((j, i) => (
              <RunRow
                key={j.id}
                j={j}
                index={i}
                now={clock}
                defaultBranch={defaultBranch}
                named={scope.kind !== "project"}
                narrow={narrow}
                inventoryColumn={scope.kind !== "inventory"}
                selected={selected.has(j.id)}
                onSelect={(on) => toggle(j.id, on)}
                onRelaunch={relaunch}
                onCancel={(x) => setCanceling([x])}
              />
            ))}
          </Tbody>
        </Table>
        {data && !items.length && (
          <EmptyState
            titleText={filtered ? "No job run matches" : "No job runs in this period"}
            headingLevel="h3"
            variant="sm"
          >
            <EmptyStateBody>
              {filtered ? (
                <Button variant="link" isInline onClick={clearFilters}>
                  Clear the filters
                </Button>
              ) : (
                (range !== "all" || span) && (
                  <Button
                    variant="link"
                    isInline
                    onClick={() => update({ range: "all", ...SPAN_PARAMS })}
                  >
                    Show all time
                  </Button>
                )
              )}
            </EmptyStateBody>
          </EmptyState>
        )}
      </TableWrap>
    </>
  );

  return (
    <div className="glodrik-runs">
      {per.chart && (
        // A bar narrows the list to its day (and status); a day's column to the day.
        <ActivityCharts
          days={chartDays}
          commits={commits.data ?? []}
          height={170}
          subtitle={chartScope}
          onDay={(d, s) =>
            update({
              range: null,
              from: String(d.start),
              to: String(d.end),
              ...(s ? { status: [s] } : {}),
            })
          }
        />
      )}

      {(runs.error || error) && (
        <Alert variant="danger" isInline isPlain title={runs.error ?? error} />
      )}

      {frame ? frame(list) : <div className="glodrik-panel">{list}</div>}
      {data && (
        <TableFooter
          total={data.total}
          page={page}
          perPage={perPage}
          onPage={(n) => update({ page: n === 1 ? null : String(n) })}
          onPerPage={(n) => update({ rows: n === DEFAULT_PER_PAGE ? null : String(n), page: null })}
        />
      )}
      {canceling && (
        <CancelJobsModal
          jobs={canceling}
          onClose={() => setCanceling(null)}
          onDone={() => {
            setSelected(new Set());
            runs.reload();
          }}
        />
      )}
      {relauncher.dialog}
    </div>
  );
}

function RunRow({
  j,
  index,
  now,
  defaultBranch,
  named,
  narrow,
  inventoryColumn,
  selected,
  onSelect,
  onRelaunch,
  onCancel,
}: {
  /** Name the project of a sync (outside the project's own list). */
  named: boolean;
  /** Inventory and trigger under the name, values cut to a line. */
  narrow: boolean;
  /** Not on an inventory's own list. */
  inventoryColumn: boolean;
  j: JobRun;
  index: number;
  now: number;
  defaultBranch: string;
  selected: boolean;
  onSelect: (on: boolean) => void;
  onRelaunch: (j: Job, revision?: "same" | "latest") => void;
  onCancel: (j: Job) => void;
}) {
  const done = FINISHED.includes(j.status);
  const sync = j.kind === "project_sync" || j.kind === "inventory_sync";
  // An external run ran elsewhere: Glodrik can neither stop nor relaunch it. A test run (the CLI's) can be
  // stopped, not relaunched: its working copy is gone.
  const external = j.kind === "external";
  const testRun = j.trigger === "cli";
  const failed = j.status === "failed" || j.status === "error";
  const detail = sync ? (j.project_branch ?? defaultBranch) : j.playbook;
  const name =
    j.kind === "project_sync"
      ? named
        ? `Project sync ${j.template_name}`
        : "Project sync"
      : j.kind === "inventory_sync"
        ? `Inventory sync ${j.template_name}`
        : j.kind === "library_import"
          ? `Import ${j.template_name}`
          : j.kind === "library_sync"
            ? `Library sync ${j.template_name}`
            : j.template_name;
  // The Library's jobs start again from their own pages (an upload, Sync now), not from here.
  const library = j.kind === "library_import" || j.kind === "library_sync";
  const again = done && !external && !testRun && !library;
  // The row's one icon: stop or cancel what hasn't finished, else run it again (AGENTS.md, "Row actions").
  const main = external
    ? false
    : !done
      ? {
          label: j.status === "running" ? "Stop" : "Cancel",
          icon: j.status === "running" ? <StopIcon /> : <BanIcon />,
          onClick: () => onCancel(j),
          disabled: Boolean(j.cancel_requested_at),
        }
      : again
        ? {
            label: sync ? "Sync again" : "Relaunch",
            icon: <RedoIcon />,
            onClick: () => onRelaunch(j),
          }
        : false;
  return (
    <Tr className={failed ? "glodrik-row-failed" : undefined}>
      <Td select={{ rowIndex: index, isSelected: selected, onSelect: (_e, on) => onSelect(on) }} />
      <Td dataLabel="Job">
        <div className="glodrik-run-row">
          <RunIcon j={j} />
          <div className="glodrik-run-name">
            <Link
              to={`/jobs/${j.id}`}
              className={`glodrik-name-link${narrow ? " glodrik-ellipsis" : ""}`}
              title={narrow ? name : undefined}
            >
              {name}
            </Link>
            {j.external && (
              <>
                {" "}
                <span className="glodrik-tag">External</span>
              </>
            )}
            {testRun && (
              <>
                {" "}
                <span className="glodrik-tag">Test run</span>
              </>
            )}
            <div
              className={
                narrow
                  ? "glodrik-muted glodrik-small glodrik-ellipsis"
                  : "glodrik-muted glodrik-small"
              }
            >
              #{j.number}
              {detail && <> · {detail}</>}
            </div>
            {narrow && (
              <div className="glodrik-run-more glodrik-small">
                <span title={j.inventory_name ?? undefined}>
                  {j.inventory_name ?? <span className="glodrik-muted">no inventory</span>}
                </span>
                <TriggerCell j={j} />
              </div>
            )}
          </div>
        </div>
      </Td>
      {narrow ? (
        <Td dataLabel="Status / started" className="glodrik-run-started">
          <RunStatusCell j={j} />
          <StartedCell j={j} now={now} />
        </Td>
      ) : (
        <>
          <Td dataLabel="Status">
            <RunStatusCell j={j} />
          </Td>
          {inventoryColumn && (
            <Td dataLabel="Inventory">
              {j.inventory_name ?? <span className="glodrik-muted">—</span>}
            </Td>
          )}
          <Td dataLabel="Started / duration" className="glodrik-run-started">
            <StartedCell j={j} now={now} />
          </Td>
        </>
      )}
      <Td dataLabel="Host outcomes">
        <HostsCell h={j.hosts} running={j.status === "running"} />
      </Td>
      {!narrow && (
        <Td dataLabel="Trigger">
          <TriggerCell j={j} />
        </Td>
      )}
      <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
        <RowActions
          name={`#${j.number}`}
          main={main}
          more={[
            again &&
              !sync &&
              !!j.project_revision && {
                label: "Relaunch with the latest commit",
                onClick: () => onRelaunch(j, "latest"),
              },
            {
              label: "Copy link",
              onClick: () => void navigator.clipboard?.writeText(`${location.origin}/jobs/${j.id}`),
            },
            !done &&
              !external && {
                label: j.status === "running" ? "Stop" : "Cancel",
                danger: true,
                onClick: () => onCancel(j),
                disabled: j.cancel_requested_at ? "Canceling" : false,
              },
          ]}
        />
      </Td>
    </Tr>
  );
}
