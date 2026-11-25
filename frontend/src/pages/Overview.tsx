// The Overview page (docs: design/overview.md): the organization's automation at a glance. Figures for a period
// (job runs, success rate, median duration, active jobs), the job activity and duration charts, what needs
// attention, what runs now, the latest runs, the next schedules and how syncs stand. Live: it reloads every
// 15 seconds while the tab is visible.
import { useContext, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { Alert, Button, EmptyState, EmptyStateBody, Flex, PageSection, Progress, ProgressSize, Title, ToggleGroup, ToggleGroupItem } from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import { api, type AttentionItem, type JobRun, type Overview, type Schedule, type Team } from "../api";
import { ChartCard, ShareBar, Sparkline, statusColors, useChartTokens } from "../charts";
import { StatusLabel } from "../components/StatusLabel";
import { formatDuration, formatSeconds, TIME_ZONE } from "../components/format";
import { useLoad } from "../components/useLoad";
import { MeContext } from "../me";
import { useOrg } from "../org";
import { ActivityCharts, dayList } from "./ProjectStats";
import "./overview.css";

const DAY = 24 * 3600e3;
const LIVE_MS = 15000;
const RANGES = [{ days: 7, label: "7 days" }, { days: 30, label: "30 days" }, { days: 90, label: "90 days" }];

/** The last n days: today and the n-1 before, in the viewer's time zone, to the next minute. */
function span(days: number, now: number) {
  const end = Math.ceil(now / 60e3) * 60e3;
  const first = new Date(end - (days - 1) * DAY);
  first.setHours(0, 0, 0, 0);
  return { start: first.getTime(), end };
}

const fmtDay = (ms: number) => new Date(ms).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

/** "Today 12:00", "Tomorrow 02:00", "Thu 27 Nov 03:00". */
export function whenNext(iso: string, now = Date.now()): string {
  const d = new Date(iso);
  const time = d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(d) - day(new Date(now))) / DAY);
  if (diff === 0) return `Today ${time}`;
  if (diff === 1) return `Tomorrow ${time}`;
  return `${d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })} ${time}`;
}

/** "+18% vs previous 7 days", or nothing to compare with. */
export function change(now: number, before: number, days: number): string {
  if (!before) return now ? `none in the previous ${days} days` : `nor in the previous ${days} days`;
  const pct = Math.round(((now - before) / before) * 100);
  return `${pct > 0 ? "+" : ""}${pct}% vs previous ${days} days`;
}

function Kpi({ title, value, sub, trend, tone }: {
  title: string; value: string; sub: React.ReactNode; trend?: number[]; tone?: "good" | "bad";
}) {
  return (
    <section className="glodrik-panel glodrik-kpi" aria-label={title}>
      <div className="glodrik-kpi-title">{title}</div>
      <div className="glodrik-kpi-head">
        <div className="glodrik-kpi-value">{value}</div>
        {trend && <Sparkline values={trend} width={110} height={36} />}
      </div>
      <div className={`glodrik-small ${tone === "good" ? "glodrik-success-text" : tone === "bad" ? "glodrik-danger-text" : "glodrik-muted"}`}>{sub}</div>
    </section>
  );
}

function Panel({ title, count, link, children }: {
  title: string; count?: number; link?: { to: string; label: string }; children: React.ReactNode;
}) {
  return (
    <section className="glodrik-panel glodrik-overview-panel" aria-label={title}>
      <header className="glodrik-chart-card-head">
        <Title headingLevel="h3" size="md">
          {title}{count ? <span className="glodrik-badge glodrik-badge-compact glodrik-badge-danger glodrik-overview-count">{count}</span> : null}
        </Title>
        {link && <Link to={link.to} className="glodrik-chart-card-link">{link.label}</Link>}
      </header>
      {children}
    </section>
  );
}

function attentionLink(x: AttentionItem): { to: string; label: string } {
  switch (x.kind) {
    case "template": return { to: `/jobs/${x.job_id}?status=failed&status=unreachable`, label: "View failure" };
    case "project": return { to: `/projects/${x.id}`, label: "View project" };
    case "inventory_source": return { to: `/inventories/${x.inventory_id}?tab=sources`, label: "View source" };
    default: return { to: `/schedules/${x.id}/edit`, label: "View schedule" };
  }
}

function NeedsAttention({ items, total, onRetried }: { items: AttentionItem[]; total: number; onRetried: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  async function retry(x: AttentionItem) {
    setError(null);
    setBusy(x.id);
    try {
      await api.post(x.kind === "project" ? `/projects/${x.id}/sync` : `/inventories/${x.inventory_id}/sources/${x.id}/sync`, {});
      onRetried();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }
  return (
    <Panel title="Needs attention" count={total} link={{ to: "/jobs?status=failed", label: "Failed job runs" }}>
      {error && <Alert variant="danger" isInline isPlain title={error} className="pf-v6-u-mb-sm" />}
      {!items.length ? <p className="glodrik-muted">Nothing: the latest runs and syncs went well.</p> : (
        <ul className="glodrik-overview-list">
          {items.map((x) => {
            const link = attentionLink(x);
            return (
              <li key={`${x.kind}-${x.id}`}>
                <ExclamationCircleIcon className="glodrik-danger-text" aria-label="Problem" />
                <div className="glodrik-overview-main">
                  <div className="glodrik-strong">{x.name}</div>
                  <div className="glodrik-muted glodrik-small">{x.context}</div>
                </div>
                <div className="glodrik-overview-detail" title={x.detail}>{x.detail}</div>
                <div className="glodrik-overview-actions">
                  {x.can_retry && (
                    <Button variant="link" isInline isLoading={busy === x.id} isDisabled={!!busy} onClick={() => void retry(x)}>Retry sync</Button>
                  )}
                  <Link to={link.to}>{link.label}</Link>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

function ActiveJobs({ jobs, total, running, now }: { jobs: JobRun[]; total: number; running: number; now: number }) {
  return (
    <Panel title="Active jobs" link={{ to: "/jobs?status=running&status=pending", label: "View all" }}>
      {!jobs.length ? <p className="glodrik-muted">No job is running or waiting.</p> : (
        <ul className="glodrik-overview-list">
          {jobs.map((j) => {
            const hosts = j.hosts;
            const pct = hosts && hosts.total ? Math.round((100 * hosts.processed) / hosts.total) : null;
            return (
              <li key={j.id}>
                <StatusLabel status={j.status} />
                <div className="glodrik-overview-main">
                  <Link to={`/jobs/${j.id}`} className="glodrik-strong">{j.template_name}</Link>
                  <div className="glodrik-muted glodrik-small">
                    #{j.number}
                    {j.status === "running"
                      ? <>{hosts && hosts.total ? ` · ${hosts.processed} of ${hosts.total} hosts reached` : ""} · {formatDuration(j.started_at, null, now)}</>
                      : ` · ${j.pending_reason ?? (j.status === "waiting" ? "waiting for its sync" : "waiting for a worker")}`}
                  </div>
                </div>
                {pct !== null && j.status === "running" && (
                  <Progress value={pct} size={ProgressSize.sm} aria-label={`${j.template_name}: hosts reached`} className="glodrik-overview-progress" />
                )}
              </li>
            );
          })}
        </ul>
      )}
      {total > jobs.length && <p className="glodrik-muted glodrik-small pf-v6-u-mt-sm">and {total - jobs.length} more ({running} running in all)</p>}
    </Panel>
  );
}

function RecentRuns({ jobs }: { jobs: JobRun[] }) {
  return (
    <Panel title="Recent job runs" link={{ to: "/jobs", label: "View all" }}>
      {!jobs.length ? <p className="glodrik-muted">No finished job runs in this period.</p> : (
        <Table aria-label="Recent job runs" variant="compact">
          <Thead><Tr><Th modifier="wrap">Job run</Th><Th modifier="wrap">Inventory</Th><Th modifier="wrap">Result</Th><Th modifier="wrap">Duration</Th></Tr></Thead>
          <Tbody>
            {jobs.map((j) => (
              <Tr key={j.id}>
                <Td dataLabel="Job run"><Link to={`/jobs/${j.id}`}>{j.template_name}</Link> <span className="glodrik-muted glodrik-small">#{j.number}</span></Td>
                <Td dataLabel="Inventory">{j.inventory_name ?? "–"}</Td>
                <Td dataLabel="Result"><StatusLabel status={j.status} /></Td>
                <Td dataLabel="Duration" modifier="nowrap">{formatDuration(j.started_at, j.finished_at)}</Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      )}
    </Panel>
  );
}

function UpcomingSchedules({ schedules, now }: { schedules: Schedule[] | undefined; now: number }) {
  const next = (schedules ?? []).filter((x) => x.enabled && x.next_run_at).slice(0, 5);
  return (
    <Panel title="Upcoming schedules" link={{ to: "/schedules", label: "View schedules" }}>
      {schedules && !next.length ? <p className="glodrik-muted">No active schedules.</p> : (
        <ul className="glodrik-overview-list">
          {next.map((x) => (
            <li key={x.id}>
              <span className="glodrik-badge glodrik-badge-compact glodrik-overview-when">{whenNext(x.next_run_at!, now)}</span>
              <Link to={`/schedules/${x.id}/edit`} className="glodrik-overview-main glodrik-strong">{x.name}</Link>
              <span className="glodrik-muted glodrik-small">{x.target_name}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function Health({ title, link, parts, noun }: {
  title: string; link: { to: string; label: string }; noun: string;
  parts: { key: string; label: string; color: string; value: number }[];
}) {
  const shown = parts.filter((p) => p.value);
  const total = parts.reduce((n, p) => n + p.value, 0);
  return (
    <ChartCard title={title} link={link} legend={shown.map((p) => ({ key: p.key, label: p.label, color: p.color, value: p.value }))}>
      <ShareBar parts={parts} label={title} />
      <div className="glodrik-muted glodrik-small pf-v6-u-mt-xs">{total} {noun}</div>
    </ChartCard>
  );
}

export function OverviewPage() {
  const { current: org } = useOrg();
  const navigate = useNavigate();
  const t = useChartTokens();
  const colors = statusColors(t);
  const [days, setDays] = useState(7);
  const [now, setNow] = useState(() => Date.now());
  const [live, setLive] = useState(true);
  const period = useMemo(() => span(days, now), [days, now]);
  const overview = useLoad((s) => {
    if (!org) return Promise.resolve(undefined);
    const q = new URLSearchParams({ organization: org.id, start: new Date(period.start).toISOString(),
      end: new Date(period.end).toISOString(), tz: TIME_ZONE });
    return api.get<Overview>(`/overview?${q}`, s);
  }, [org?.id, period.start, period.end]);
  const schedules = useLoad((s) => (org ? api.get<Schedule[]>(`/schedules?organization=${org.id}`, s) : Promise.resolve([])), [org?.id]);
  // As on Templates: a user in no team yet sees why the page is empty.
  const me = useContext(MeContext);
  const teams = useLoad((s) => (org ? api.get<Team[]>(`/teams?organization=${org.id}`, s) : Promise.resolve([])), [org?.id]);
  const noAccess = !me?.is_admin && teams.data !== undefined && teams.data.length === 0;

  useEffect(() => {
    if (!live) return;
    const timer = setInterval(() => {
      if (document.hidden) return;
      setNow(Date.now());
      overview.reload();
      schedules.reload();
    }, LIVE_MS);
    return () => clearInterval(timer);
  }, [live, overview.reload, schedules.reload]);

  const o = overview.data;
  const dayRows = useMemo(() => dayList(o?.days, period.start, period.end), [o?.days, period]);
  const c = o?.current;
  const p = o?.previous;
  const rate = c && c.completed ? (100 * c.successful) / c.completed : null;
  const before = p && p.completed ? (100 * p.successful) / p.completed : null;
  const faster = c?.median_duration != null && p?.median_duration != null ? p.median_duration - c.median_duration : null;
  const runs = (from: number, to: number, status: string | null) => {
    const q = new URLSearchParams({ from: String(from), to: String(to) });
    if (status) q.set("status", status);
    return `/jobs?${q}`;
  };

  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}>
          <div>
            <Title headingLevel="h1">Overview</Title>
            <p className="glodrik-muted">Automation across {org?.name ?? "the organization"}</p>
          </div>
          <div className="glodrik-overview-controls">
            <Flex gap={{ default: "gapMd" }} alignItems={{ default: "alignItemsCenter" }} justifyContent={{ default: "justifyContentFlexEnd" }}>
              <button type="button" className="glodrik-live" aria-pressed={live} onClick={() => setLive((l) => !l)}
                title={live ? `Refreshing every ${LIVE_MS / 1000} s: click to pause` : "Paused: click to refresh live"}>
                <span className={live ? "glodrik-live-dot" : "glodrik-live-dot glodrik-live-off"} aria-hidden />
                {live ? "Live updates" : "Paused"}
              </button>
              <ToggleGroup aria-label="Period" isCompact>
                {RANGES.map((r) => (
                  <ToggleGroupItem key={r.days} text={r.label} buttonId={`range-${r.days}`} isSelected={days === r.days}
                    onChange={() => { setDays(r.days); setNow(Date.now()); }} />
                ))}
              </ToggleGroup>
            </Flex>
            <div className="glodrik-muted glodrik-small">{fmtDay(period.start)} – {fmtDay(period.end - 60e3)} · {TIME_ZONE}</div>
          </div>
        </Flex>
      </PageSection>
      {noAccess ? (
        <PageSection isFilled>
          <EmptyState titleText="No access yet" headingLevel="h2" icon={UsersIcon}>
            <EmptyStateBody>You don't have access to any team yet. Ask an admin of your organization or team.</EmptyStateBody>
          </EmptyState>
        </PageSection>
      ) : (
      <PageSection isFilled>
        {overview.error && <Alert variant="danger" isInline title={overview.error} className="pf-v6-u-mb-md" />}
        <div className="glodrik-overview-kpis">
          <Kpi title="Completed job runs" value={c ? String(c.completed) : "–"} trend={dayRows.map((d) => d.successful + d.failed + d.canceled)}
            sub={c && p ? change(c.completed, p.completed, days) : ""} />
          <Kpi title="Success rate" value={rate === null ? "–" : `${rate.toFixed(1)}%`}
            tone={rate !== null && before !== null ? (rate >= before ? "good" : "bad") : undefined}
            sub={c ? `${c.successful} successful · ${c.failed} failed · ${c.canceled} canceled` : ""} />
          <Kpi title="Median duration" value={c?.median_duration != null ? formatSeconds(c.median_duration) : "–"}
            trend={dayRows.map((d) => d.median ?? 0)}
            tone={faster === null || Math.abs(faster) < 1 ? undefined : faster > 0 ? "good" : "bad"}
            sub={faster === null ? (c?.p95_duration != null ? `95th percentile ${formatSeconds(c.p95_duration)}` : "")
              : Math.abs(faster) < 1 ? `as fast as the previous ${days} days`
                : `${formatSeconds(Math.abs(faster))} ${faster > 0 ? "faster" : "slower"} than the previous ${days} days`} />
          <Kpi title="Active jobs" value={o ? String(o.active_total) : "–"}
            sub={o ? `${o.active_running} running · ${o.active_total - o.active_running} waiting` : ""} />
        </div>
        <ActivityCharts days={dayRows} commits={[]} height={190} link={{ to: runs(period.start, period.end, null), label: "Job runs" }}
          onDay={(d, status) => navigate(runs(d.start, d.end, status))} />
        <div className="glodrik-overview-grid">
          <NeedsAttention items={o?.attention ?? []} total={o?.attention_total ?? 0} onRetried={overview.reload} />
          <ActiveJobs jobs={o?.active ?? []} total={o?.active_total ?? 0} running={o?.active_running ?? 0} now={now} />
          <RecentRuns jobs={o?.recent ?? []} />
          <UpcomingSchedules schedules={schedules.data} now={now} />
          <Health title="Project sync health" link={{ to: "/projects", label: "Projects" }} noun="projects" parts={[
            { key: "synced", label: "synced", color: colors.successful!, value: o?.projects.synced ?? 0 },
            { key: "syncing", label: "syncing", color: t.info, value: o?.projects.syncing ?? 0 },
            { key: "failed", label: "failed", color: colors.failed!, value: o?.projects.failed ?? 0 },
            { key: "never", label: "never synced", color: t.neutral, value: o?.projects.never ?? 0 },
            { key: "local", label: "local (no sync)", color: t.teal, value: o?.projects.local ?? 0 },
          ]} />
          <Health title="Inventory source health" link={{ to: "/inventories", label: "Inventories" }} noun="inventory sources and static inventories" parts={[
            { key: "synced", label: "synced", color: colors.successful!, value: o?.sources.synced ?? 0 },
            { key: "syncing", label: "syncing", color: t.info, value: o?.sources.syncing ?? 0 },
            { key: "failed", label: "failed", color: colors.failed!, value: o?.sources.failed ?? 0 },
            { key: "never", label: "never synced", color: t.neutral, value: o?.sources.never ?? 0 },
            { key: "static", label: "static inventories", color: t.teal, value: o?.sources.static ?? 0 },
          ]} />
        </div>
      </PageSection>
      )}
    </>
  );
}
