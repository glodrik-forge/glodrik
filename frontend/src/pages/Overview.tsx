// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The Overview page (docs: design/overview.md): the organization's automation at a glance. Figures for a period
// (job runs, success rate, typical run, active jobs, each compared with the period before), the job activity and duration charts, what needs
// attention, what runs now, the latest runs, the next schedules and how syncs stand. Live: it reloads every
// 15 seconds while the tab is visible.

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  Flex,
  PageSection,
  Progress,
  ProgressSize,
  Title,
  ToggleGroup,
  ToggleGroupItem,
} from "@patternfly/react-core";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useContext, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import {
  type AttentionItem,
  api,
  type JobRun,
  type Overview,
  type Schedule,
  type Team,
} from "../api";
import { ChartCard, ShareBar, Sparkline, statusColors, useChartTokens } from "../charts";
import { ActivityCharts, dayList } from "../components/ActivityCharts";
import {
  formatClock,
  formatDate,
  formatDateRange,
  formatDuration,
  formatSeconds,
  recentDays,
  TIME_ZONE,
} from "../components/format";
import { LiveUpdates } from "../components/LiveUpdates";
import { MetricCard } from "../components/MetricCard";
import { OpenListLink } from "../components/OpenListLink";
import { ShareSummary } from "../components/ShareSummary";
import { StatusLabel } from "../components/StatusLabel";
import { LIVE_REFRESH_MS, useLiveRefresh } from "../components/useLiveRefresh";
import { useLoad } from "../components/useLoad";
import { MeContext } from "../me";
import { useOrg } from "../org";
import "./overview.css";
import { useSort } from "../components/useSort";

const DAY = 24 * 3600e3;
const RANGES = [
  { days: 7, label: "7 days" },
  { days: 30, label: "30 days" },
  { days: 90, label: "90 days" },
];

/** "Today 12:00", "Tomorrow 02:00", "Thu Nov-27 03:00". */
export function whenNext(iso: string, now = Date.now()): string {
  const d = new Date(iso);
  const time = formatClock(d);
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(d) - day(new Date(now))) / DAY);
  if (diff === 0) return `Today ${time}`;
  if (diff === 1) return `Tomorrow ${time}`;
  return `${formatDate(d, { weekday: true, year: false })} ${time}`;
}

/** "+18% vs previous 7 days", or nothing to compare with. */
export function change(now: number, before: number, days: number): string {
  if (!before)
    return now ? `None in the previous ${days} days` : `None in the previous ${days} days either`;
  const pct = Math.round(((now - before) / before) * 100);
  return `${pct > 0 ? "+" : ""}${pct}% vs previous ${days} days`;
}

/** Where a problem's name leads: a failed job to its failures, a project, an inventory's sources, a schedule. */
function attentionLink(x: AttentionItem): string {
  switch (x.kind) {
    case "template":
      return `/jobs/${x.job_id}?status=failed&status=unreachable`;
    case "project":
      return `/projects/${x.id}`;
    case "inventory_source":
      return `/inventories/${x.inventory_id}?tab=sources`;
    default:
      return `/schedules/${x.id}/edit`;
  }
}

function NeedsAttention({
  items,
  total,
  onRetried,
}: {
  items: AttentionItem[];
  total: number;
  onRetried: () => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  async function retry(x: AttentionItem) {
    setError(null);
    setBusy(x.id);
    try {
      await api.post(
        x.kind === "project"
          ? `/projects/${x.id}/sync`
          : `/inventories/${x.inventory_id}/sources/${x.id}/sync`,
        {},
      );
      onRetried();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }
  const title =
    total > 0 && items.length === total && items.every((item) => item.kind === "template")
      ? "Recent failures"
      : "Needs attention";
  const badge =
    total > 0 ? (
      <span className="glodrik-badge glodrik-badge-compact glodrik-badge-danger glodrik-overview-count">
        {total}
      </span>
    ) : undefined;
  return (
    <ChartCard
      title={title}
      badge={badge}
      link={{ to: "/jobs?status=failed", list: "failed jobs" }}
    >
      {error && <Alert variant="danger" isInline isPlain title={error} className="pf-v6-u-mb-sm" />}
      {!items.length ? (
        <p className="glodrik-muted">Nothing: the latest runs and syncs went well.</p>
      ) : (
        <ul className="glodrik-overview-list">
          {items.map((x) => {
            return (
              <li key={`${x.kind}-${x.id}`}>
                <ExclamationCircleIcon className="glodrik-danger-text" aria-label="Problem" />
                <div className="glodrik-overview-main">
                  <Link to={attentionLink(x)} className="glodrik-name-link">
                    {x.name}
                  </Link>
                  <div className="glodrik-muted glodrik-small">{x.context}</div>
                </div>
                <div className="glodrik-overview-detail" title={x.detail}>
                  {x.detail}
                </div>
                {x.can_retry && (
                  <div className="glodrik-overview-actions">
                    <Button
                      variant="link"
                      isInline
                      isLoading={busy === x.id}
                      isDisabled={!!busy}
                      onClick={() => void retry(x)}
                    >
                      Retry sync
                    </Button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </ChartCard>
  );
}

function ActivitySection({
  title,
  to,
  list,
  children,
}: {
  title: string;
  to: string;
  list: string;
  children: React.ReactNode;
}) {
  return (
    <section aria-label={title} className="glodrik-overview-activity-section">
      <header className="glodrik-chart-card-head">
        <h4 className="glodrik-strong">{title}</h4>
        <OpenListLink to={to} list={list} className="glodrik-chart-card-link" />
      </header>
      {children}
    </section>
  );
}

function ActiveJobs({
  jobs,
  total,
  running,
  now,
}: {
  jobs: JobRun[];
  total: number;
  running: number;
  now: number;
}) {
  return (
    <ActivitySection title="Active jobs" to="/jobs?status=running&status=queued" list="active jobs">
      {!jobs.length ? (
        <p className="glodrik-muted">No jobs running or waiting.</p>
      ) : (
        <ul className="glodrik-overview-list">
          {jobs.map((j) => {
            const hosts = j.hosts;
            const pct =
              hosts && hosts.total ? Math.round((100 * hosts.processed) / hosts.total) : null;
            return (
              <li key={j.id}>
                <StatusLabel status={j.status} />
                <div className="glodrik-overview-main">
                  <Link to={`/jobs/${j.id}`} className="glodrik-name-link">
                    {j.template_name}
                  </Link>
                  <div className="glodrik-muted glodrik-small">
                    #{j.number}
                    {j.status === "running" ? (
                      <>
                        {hosts && hosts.total
                          ? ` · ${hosts.processed} of ${hosts.total} hosts reached`
                          : ""}{" "}
                        · {formatDuration(j.started_at, null, now)}
                      </>
                    ) : (
                      ` · ${j.pending_reason ?? (j.status === "waiting" ? "waiting for its sync" : "waiting for a worker")}`
                    )}
                  </div>
                </div>
                {pct !== null && j.status === "running" && (
                  <Progress
                    value={pct}
                    size={ProgressSize.sm}
                    aria-label={`${j.template_name}: hosts reached`}
                    className="glodrik-overview-progress"
                  />
                )}
              </li>
            );
          })}
        </ul>
      )}
      {total > jobs.length && (
        <p className="glodrik-muted glodrik-small pf-v6-u-mt-sm">
          and {total - jobs.length} more ({running} running in all)
        </p>
      )}
    </ActivitySection>
  );
}

function RecentRuns({ jobs }: { jobs: JobRun[] }) {
  const { sorted, th } = useSort(jobs, {
    job: (j) => j.template_name,
    inventory: (j) => j.inventory_name,
    result: (j) => j.status,
    duration: (j) =>
      j.started_at && j.finished_at
        ? new Date(j.finished_at).getTime() - new Date(j.started_at).getTime()
        : null,
  });
  return (
    <ChartCard title="Recent jobs" link={{ to: "/jobs", list: "jobs" }}>
      {!jobs.length ? (
        <p className="glodrik-muted">No finished jobs yet.</p>
      ) : (
        <Table aria-label="Recent jobs" variant="compact" className="glodrik-summary-table">
          <Thead>
            <Tr>
              <Th sort={th("job")} modifier="wrap">
                Job
              </Th>
              <Th sort={th("inventory")} modifier="wrap">
                Inventory
              </Th>
              <Th sort={th("result")} modifier="wrap">
                Result
              </Th>
              <Th sort={th("duration")} modifier="wrap">
                Duration
              </Th>
            </Tr>
          </Thead>
          <Tbody>
            {sorted.map((j) => (
              <Tr key={j.id}>
                <Td dataLabel="Job">
                  <Link to={`/jobs/${j.id}`} className="glodrik-name-link">
                    {j.template_name}
                  </Link>{" "}
                  <span className="glodrik-muted glodrik-small">#{j.number}</span>
                </Td>
                <Td dataLabel="Inventory">{j.inventory_name ?? "–"}</Td>
                <Td dataLabel="Result">
                  <StatusLabel status={j.status} />
                </Td>
                <Td dataLabel="Duration" modifier="nowrap">
                  {formatDuration(j.started_at, j.finished_at)}
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      )}
    </ChartCard>
  );
}

function UpcomingSchedules({ schedules, now }: { schedules: Schedule[] | undefined; now: number }) {
  const next = (schedules ?? []).filter((x) => x.enabled && x.next_run_at).slice(0, 5);
  return (
    <ActivitySection title="Upcoming schedules" to="/schedules" list="schedules">
      {schedules && !next.length ? (
        <p className="glodrik-muted">No active schedules.</p>
      ) : (
        <ul className="glodrik-overview-list">
          {next.map((x) => (
            <li key={x.id}>
              <span className="glodrik-badge glodrik-badge-compact glodrik-overview-when">
                {whenNext(x.next_run_at!, now)}
              </span>
              <Link
                to={`/schedules/${x.id}/edit`}
                className="glodrik-overview-main glodrik-name-link"
              >
                {x.name}
              </Link>
              <span className="glodrik-muted glodrik-small">{x.target_name}</span>
            </li>
          ))}
        </ul>
      )}
    </ActivitySection>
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
  const period = useMemo(() => recentDays(days, now), [days, now]);
  const overview = useLoad(
    (s) => {
      if (!org) return Promise.resolve(undefined);
      const q = new URLSearchParams({
        organization: org.id,
        start: new Date(period.start).toISOString(),
        end: new Date(period.end).toISOString(),
        tz: TIME_ZONE,
      });
      return api.get<Overview>(`/overview?${q}`, s);
    },
    [org?.id, period.start, period.end],
  );
  const schedules = useLoad(
    (s) =>
      org ? api.get<Schedule[]>(`/schedules?organization=${org.id}`, s) : Promise.resolve([]),
    [org?.id],
  );
  // As on Templates: a user in no team yet sees why the page is empty.
  const me = useContext(MeContext);
  const teams = useLoad(
    (s) => (org ? api.get<Team[]>(`/teams?organization=${org.id}`, s) : Promise.resolve([])),
    [org?.id],
  );
  const noAccess = !me?.is_admin && teams.data !== undefined && teams.data.length === 0;

  useLiveRefresh(live, LIVE_REFRESH_MS, () => {
    setNow(Date.now());
    overview.reload();
    schedules.reload();
  });

  const o = overview.data;
  const dayRows = useMemo(() => dayList(o?.days, period.start, period.end), [o?.days, period]);
  const c = o?.current;
  const p = o?.previous;
  const rate = c && c.completed ? (100 * c.successful) / c.completed : null;
  const before = p && p.completed ? (100 * p.successful) / p.completed : null;
  const points = rate !== null && before !== null ? Math.round((rate - before) * 10) / 10 : null;
  const faster =
    c?.median_duration != null && p?.median_duration != null
      ? p.median_duration - c.median_duration
      : null;
  const results = c
    ? (["successful", "failed", "error", "canceled"] as const).map((status) => ({
        key: status,
        label: status[0]!.toUpperCase() + status.slice(1),
        color: colors[status]!,
        value: c[status],
      }))
    : [];
  const runs = (from: number, to: number, status: string | null) => {
    const q = new URLSearchParams({ from: String(from), to: String(to) });
    if (status) q.set("status", status);
    return `/jobs?${q}`;
  };

  return (
    <>
      <PageSection className="glodrik-overview glodrik-overview-heading">
        <Flex
          flexWrap={{ default: "wrap" }}
          justifyContent={{ default: "justifyContentSpaceBetween" }}
          alignItems={{ default: "alignItemsFlexStart" }}
        >
          <div>
            <Title headingLevel="h1">Overview</Title>
            <p className="glodrik-muted">Automation across {org?.name ?? "the organization"}</p>
          </div>
          <div className="glodrik-overview-controls">
            <div className="glodrik-overview-control-row">
              <LiveUpdates
                active={live}
                onToggle={() => setLive((active) => !active)}
                interval={LIVE_REFRESH_MS}
              />
              <ToggleGroup aria-label="Period" isCompact>
                {RANGES.map((r) => (
                  <ToggleGroupItem
                    key={r.days}
                    text={r.label}
                    buttonId={`range-${r.days}`}
                    isSelected={days === r.days}
                    onChange={() => {
                      setDays(r.days);
                      setNow(Date.now());
                    }}
                  />
                ))}
              </ToggleGroup>
            </div>
            <div className="glodrik-muted glodrik-small">
              {formatDateRange(period.start, Math.max(period.start, period.end - 1))} · {TIME_ZONE}
            </div>
          </div>
        </Flex>
      </PageSection>
      {noAccess ? (
        <PageSection isFilled className="glodrik-overview">
          <EmptyState titleText="No access yet" headingLevel="h2" icon={UsersIcon}>
            <EmptyStateBody>
              You don't have access to any team yet. Ask an admin of your organization or team.
            </EmptyStateBody>
          </EmptyState>
        </PageSection>
      ) : (
        <PageSection
          isFilled
          hasBodyWrapper={false}
          className="glodrik-overview glodrik-overview-content"
        >
          {overview.error && <Alert variant="danger" isInline title={overview.error} />}
          <div className="glodrik-kpis">
            <MetricCard
              title="Completed jobs"
              value={c ? String(c.completed) : "–"}
              visualization={
                <Sparkline
                  values={dayRows.map((d) => d.successful + d.failed + d.error + d.canceled)}
                />
              }
              compare={c && p && change(c.completed, p.completed, days)}
            />
            <MetricCard
              title="Success rate"
              value={rate === null ? "–" : `${rate.toFixed(1)}%`}
              visualization={
                rate !== null && (
                  <div className="glodrik-overview-success-bar">
                    <ShareBar parts={results} label="Completed job outcomes" />
                  </div>
                )
              }
              note={
                c &&
                `${c.successful} successful · ${c.failed} failed · ${c.error} error · ${c.canceled} canceled`
              }
              compare={
                points === null
                  ? undefined
                  : points === 0
                    ? `as in the previous ${days} days`
                    : `${points > 0 ? "+" : "−"}${Math.abs(points)} percentage points vs previous ${days} days`
              }
              tone={points ? (points > 0 ? "good" : "bad") : undefined}
            />
            <MetricCard
              title="Typical run"
              value={c?.median_duration != null ? formatSeconds(c.median_duration) : "–"}
              visualization={<Sparkline values={dayRows.map((d) => d.median ?? 0)} />}
              note={c?.p95_duration != null && `95% finish within ${formatSeconds(c.p95_duration)}`}
              compare={
                faster === null
                  ? undefined
                  : Math.abs(faster) < 1
                    ? `as fast as the previous ${days} days`
                    : `${formatSeconds(Math.abs(faster))} ${faster > 0 ? "faster" : "slower"} than the previous ${days} days`
              }
              tone={
                faster === null || Math.abs(faster) < 1 ? undefined : faster > 0 ? "good" : "bad"
              }
            />
            <MetricCard
              title="Active jobs"
              value={o ? String(o.active_total) : "–"}
              note={
                o && `${o.active_running} running · ${o.active_total - o.active_running} waiting`
              }
            />
          </div>
          <ActivityCharts
            days={dayRows}
            commits={[]}
            height={155}
            className="glodrik-overview-charts"
            link={{ to: runs(period.start, period.end, null), list: "jobs" }}
            onDay={(d, status) => navigate(runs(d.start, d.end, status))}
          />
          <div className="glodrik-overview-grid glodrik-overview-activity">
            <NeedsAttention
              items={o?.attention ?? []}
              total={o?.attention_total ?? 0}
              onRetried={overview.reload}
            />
            <ChartCard title="Current activity">
              <ActiveJobs
                jobs={o?.active ?? []}
                total={o?.active_total ?? 0}
                running={o?.active_running ?? 0}
                now={now}
              />
              <UpcomingSchedules schedules={schedules.data} now={now} />
            </ChartCard>
          </div>
          <RecentRuns jobs={o?.recent ?? []} />
          <div className="glodrik-overview-grid">
            <ShareSummary
              title="Project sources"
              link={{ to: "/projects", list: "projects" }}
              noun="projects"
              parts={[
                {
                  key: "synced",
                  label: "Synced",
                  color: colors.successful!,
                  value: o?.projects.synced ?? 0,
                },
                {
                  key: "syncing",
                  label: "Syncing",
                  color: t.progress,
                  value: o?.projects.syncing ?? 0,
                },
                {
                  key: "failed",
                  label: "Failed",
                  color: colors.failed!,
                  value: o?.projects.failed ?? 0,
                },
                {
                  key: "never",
                  label: "Never synced",
                  color: t.neutral,
                  value: o?.projects.never ?? 0,
                },
                { key: "local", label: "Local", color: t.local, value: o?.projects.local ?? 0 },
              ]}
            />
            <ShareSummary
              title="Inventory sources"
              link={{ to: "/inventories", list: "inventories" }}
              noun="inventory sources and static inventories"
              parts={[
                {
                  key: "synced",
                  label: "Synced",
                  color: colors.successful!,
                  value: o?.sources.synced ?? 0,
                },
                {
                  key: "syncing",
                  label: "Syncing",
                  color: t.progress,
                  value: o?.sources.syncing ?? 0,
                },
                {
                  key: "failed",
                  label: "Failed",
                  color: colors.failed!,
                  value: o?.sources.failed ?? 0,
                },
                {
                  key: "never",
                  label: "Never synced",
                  color: t.neutral,
                  value: o?.sources.never ?? 0,
                },
                {
                  key: "static",
                  label: "Static inventories",
                  color: t.local,
                  value: o?.sources.static ?? 0,
                },
              ]}
            />
          </div>
        </PageSection>
      )}
    </>
  );
}
