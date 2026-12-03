// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import {
  Alert,
  Switch,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import CodeBranchIcon from "@patternfly/react-icons/dist/esm/icons/code-branch-icon";
import { useCallback, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api, type Compared, type ProjectStats } from "../api";
import { ChartCard, HBars, Heatmap, Sparkline, statusColors, useChartTokens } from "../charts";
import { ActivityCharts, type Day, dayList } from "../components/ActivityCharts";
import { FilterSelect } from "../components/FilterSelect";
import { formatHour, formatSeconds, formatTime } from "../components/format";
import { MetricCard } from "../components/MetricCard";
import { OpenListLink } from "../components/OpenListLink";
import { PeriodPicker, usePeriod } from "../components/Period";
import { useLoad } from "../components/useLoad";
import "./project-stats.css";
import type { ObjectScope } from "./JobRuns";

/** The browser's time zone for the heatmap, if it's a plain IANA name. */
export function timeZone(): string {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  return /^[A-Za-z0-9_+\-/]{1,64}$/.test(tz) ? tz : "UTC";
}

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const hours = () => Array.from({ length: 24 }, (_, h) => formatHour(h)); // in the date format (format.ts)

/** Job starts per weekday and hour: a grid, darker for more. */
function ActivityHeatmap({ counts, tz }: { counts: number[][]; tz: string }) {
  const cellTitle = useCallback(
    (d: number, h: number, n: number) =>
      `${WEEKDAYS[d]} ${formatHour(h, { minutes: true })}: ${n} job${n === 1 ? "" : "s"}`,
    [],
  );
  const columns = useMemo(hours, []);
  return (
    <ChartCard title="Activity heatmap" subtitle={`Job starts · ${tz}`}>
      <Heatmap
        rows={WEEKDAYS}
        columns={columns}
        values={counts}
        label="Job starts per weekday and hour"
        cellTitle={cellTitle}
      />
    </ChartCard>
  );
}

/** The tab's charts, Glodrik's own (src/charts): bars and lines over the period's days with new commits marked,
 * playbooks and failure hotspots (an inventory's: its templates and the hosts that failed most); a bar opens its
 * job runs on the Job runs tab, a host its page. */
function ProjectCharts({
  scope,
  st,
  days,
  period,
  template,
  inventory,
  syncs,
}: {
  scope: ObjectScope;
  st?: ProjectStats;
  days: Day[];
  period: { start: number; end: number };
  template: string[];
  inventory: string[];
  /** The project's syncs count too; without, the charts' links open its playbook jobs only. */
  syncs: boolean;
}) {
  const page =
    scope.kind === "project"
      ? `/projects/${scope.project.id}`
      : scope.kind === "inventory"
        ? `/inventories/${scope.inventory.id}`
        : `/templates/${scope.template.id}`;
  const navigate = useNavigate();
  const t = useChartTokens();
  const colors = statusColors(t);
  // The job runs tab with this tab's template and inventory, for a span of time and more filters.
  const runs = useCallback(
    (from: number, to: number, more: Record<string, string> = {}) => {
      const q = new URLSearchParams({ tab: "jobs", from: String(from), to: String(to) });
      for (const v of template) q.append("template", v);
      if (scope.kind !== "template" && !syncs && !template.length) q.set("template", "playbook");
      if (scope.kind !== "inventory") for (const v of inventory) q.append("inventory", v);
      for (const [k, v] of Object.entries(more)) q.set(k, v);
      return `${page}?${q}`;
    },
    [page, scope.kind, syncs, template, inventory],
  );
  // A hotspot without a template is the project's own syncs.
  const hotspotName = (h: {
    template_id: string | null;
    template_name: string | null;
    inventory_name: string | null;
  }) =>
    h.template_id === null
      ? "Project syncs"
      : (scope.kind === "project" ? `${h.template_name} / ` : "") +
        (h.inventory_name ?? "(inventory gone)");
  const playbooks = st?.playbooks ?? [];
  const usage = useMemo(
    () => [
      {
        key: "other",
        label: "Other runs",
        color: t.accent,
        data: playbooks.map((x) => x.runs - x.failed),
      },
      {
        key: "failed",
        label: "Failed",
        color: colors.failed!,
        data: playbooks.map((x) => x.failed),
      },
    ],
    [playbooks, t, colors],
  );
  const hotspots = st?.hotspots ?? [];
  const failures = useMemo(
    () => [
      {
        key: "failed",
        label: "Failed",
        color: colors.failed!,
        data: hotspots.map((h) => h.failed),
      },
    ],
    [hotspots, colors],
  );
  const templates = st?.templates ?? [];
  const templateUse = useMemo(
    () => [
      {
        key: "other",
        label: "Other runs",
        color: t.accent,
        data: templates.map((x) => x.runs - x.failed),
      },
      {
        key: "failed",
        label: "Failed",
        color: colors.failed!,
        data: templates.map((x) => x.failed),
      },
    ],
    [templates, t, colors],
  );
  const hosts = st?.failing_hosts ?? [];
  const hostFailures = useMemo(
    () => [
      { key: "failed", label: "Failed", color: colors.failed!, data: hosts.map((h) => h.failed) },
      {
        key: "unreachable",
        label: "Unreachable",
        color: colors.unreachable!,
        data: hosts.map((h) => h.unreachable),
      },
    ],
    [hosts, colors],
  );
  const inventoryId = scope.kind === "inventory" ? scope.inventory.id : null;
  return (
    <>
      <ActivityCharts
        days={days}
        commits={st?.commits ?? []}
        link={{ to: runs(period.start, period.end), list: "job runs" }}
        onDay={(d, status) => navigate(runs(d.start, d.end, status ? { status } : {}))}
      />
      {inventoryId ? (
        <div className="glodrik-stats-row">
          <ChartCard title="Template usage" legend={templateUse}>
            {templates.length ? (
              <HBars
                label="Runs per template, failed ones apart; select a bar for its job runs"
                categories={templates.map((x) => x.template_name)}
                series={templateUse}
                onBarClick={(i) => {
                  const x = templates[i];
                  if (x?.template_id)
                    navigate(runs(period.start, period.end, { template: x.template_id }));
                }}
              />
            ) : (
              <p className="glodrik-muted">No runs in this period.</p>
            )}
          </ChartCard>
          <ChartCard
            title="Hosts failing most"
            legend={hostFailures}
            link={{
              to: runs(period.start, period.end, { status: "failed" }),
              list: "failed job runs",
            }}
          >
            {hosts.length ? (
              <HBars
                label="Jobs per host where it failed or was unreachable; select a bar for the host"
                categories={hosts.map((h) => h.host)}
                series={hostFailures}
                onBarClick={(i) => {
                  const h = hosts[i];
                  if (h?.host_id) navigate(`/inventories/${inventoryId}/hosts/${h.host_id}`);
                }}
              />
            ) : (
              <p className="glodrik-muted">No failures in this period.</p>
            )}
          </ChartCard>
          {st && <ActivityHeatmap counts={st.heatmap} tz={timeZone()} />}
        </div>
      ) : (
        <div className="glodrik-stats-row">
          <ChartCard title="Playbook usage" legend={usage}>
            {playbooks.length ? (
              <HBars
                label="Runs per playbook, failed ones apart; select a bar for its job runs"
                categories={playbooks.map((x) => x.playbook ?? "(unknown)")}
                series={usage}
                onBarClick={(i) =>
                  playbooks[i]?.playbook &&
                  navigate(runs(period.start, period.end, { q: playbooks[i]!.playbook! }))
                }
              />
            ) : (
              <p className="glodrik-muted">No runs in this period.</p>
            )}
          </ChartCard>
          <ChartCard
            title="Failure hotspots"
            link={{
              to: runs(period.start, period.end, { status: "failed" }),
              list: "failed job runs",
            }}
          >
            {hotspots.length ? (
              <HBars
                label={
                  scope.kind === "project"
                    ? "Failed jobs per template and inventory; select a bar for them"
                    : "Failed jobs per inventory; select a bar for them"
                }
                categories={hotspots.map(hotspotName)}
                series={failures}
                onBarClick={(i) => {
                  const h = hotspots[i];
                  if (!h) return;
                  const more: Record<string, string> = { status: "failed" };
                  if (scope.kind === "project") more.template = h.template_id ?? "sync";
                  if (h.inventory_id) more.inventory = h.inventory_id;
                  navigate(runs(period.start, period.end, more));
                }}
              />
            ) : (
              <p className="glodrik-muted">No failures in this period.</p>
            )}
          </ChartCard>
          {st && <ActivityHeatmap counts={st.heatmap} tz={timeZone()} />}
        </div>
      )}
    </>
  );
}

/** A figure with how it compares to the period before; better: which direction is good (none: neutral). */
export function Kpi({
  title,
  value,
  compared,
  delta,
  better,
  trend,
}: {
  title: string;
  value: string;
  compared: Compared;
  delta: (cur: number, prev: number) => string;
  better?: "up" | "down";
  trend?: number[];
}) {
  const { current: cur, previous: prev } = compared;
  let note = "nothing to compare with";
  let tone: "good" | "bad" | undefined;
  if (cur !== null && prev !== null) {
    note = delta(cur, prev);
    if (better && cur !== prev) tone = cur > prev === (better === "up") ? "good" : "bad";
  }
  return (
    <MetricCard
      title={title}
      value={value}
      compare={note}
      tone={tone}
      visualization={trend && <Sparkline values={trend} />}
    />
  );
}

export const signed = (n: number, unit = "") =>
  `${n > 0 ? "+" : n < 0 ? "−" : "±"}${Math.abs(n)}${unit}`;

/** The Statistics tab of a project, of a template (its jobs, with its project's commits and syncs), or of an
 * inventory (the jobs on it, with its sources' syncs). */
export function StatsTab({ scope }: { scope: ObjectScope }) {
  const p = scope.kind !== "inventory" ? scope.project : undefined;
  const statsPath =
    scope.kind === "project"
      ? `/projects/${scope.project.id}/stats`
      : scope.kind === "inventory"
        ? `/inventories/${scope.inventory.id}/stats`
        : `/templates/${scope.template.id}/stats`;
  const sourced = scope.kind === "inventory" && scope.inventory.sources.length > 0;
  const picked = usePeriod();
  const { period, valid } = picked;
  const [template, setTemplate] = useState<string[]>([]);
  const [inventory, setInventory] = useState<string[]>([]);
  const [branch, setBranch] = useState<string[]>([]);
  const [ee, setEe] = useState<string[]>([]);
  const mayHaveSyncs = (scope.kind === "project" && p?.kind === "git") || sourced;
  const [withSyncs, setWithSyncs] = useState(true);
  const syncs = mayHaveSyncs && withSyncs;
  const clearFilters = () => {
    setTemplate([]);
    setInventory([]);
    setBranch([]);
    setEe([]);
  };

  const params = new URLSearchParams({
    start: new Date(period.start).toISOString(),
    end: new Date(period.end).toISOString(),
  });
  for (const [k, vs] of [
    ["template", template],
    ["inventory", inventory],
    ["branch", branch],
    ["ee", ee],
  ] as const) {
    for (const v of vs) params.append(k, v);
  }
  params.set("tz", timeZone());
  if (syncs) params.set("syncs", "true");
  const query = params.toString();
  const stats = useLoad(
    (s) => (valid ? api.get<ProjectStats>(`${statsPath}?${query}`, s) : Promise.resolve(undefined)),
    [statsPath, query, valid],
  );
  const st = stats.data;

  const days = useMemo(() => dayList(st?.days, period.start, period.end), [st, period]);
  // A filter's options, and its choices the period has no runs of, so they stay removable.
  const options = (list: { value: string; label: string }[], chosen: string[]) => [
    ...list,
    ...chosen.filter((c) => !list.some((o) => o.value === c)).map((c) => ({ value: c, label: c })),
  ];
  const branchName = (b: string | null) => b ?? `${p?.synced_branch ?? "default branch"} (default)`;
  const sy = st?.syncs;

  return (
    <div className="glodrik-stats">
      <Toolbar clearAllFilters={clearFilters} className="glodrik-stats-toolbar">
        <ToolbarContent alignItems="center">
          <ToolbarGroup variant="filter-group">
            {scope.kind !== "template" && (
              <FilterSelect
                category="Template"
                chosen={template}
                onChange={setTemplate}
                options={options(
                  (st?.filters.templates ?? []).map((t) => ({ value: t.id, label: t.name })),
                  template,
                )}
              />
            )}
            {scope.kind !== "inventory" && (
              <FilterSelect
                category="Inventory"
                chosen={inventory}
                onChange={setInventory}
                options={options(
                  (st?.filters.inventories ?? []).map((i) => ({ value: i.id, label: i.name })),
                  inventory,
                )}
              />
            )}
            {scope.kind !== "inventory" && (
              <FilterSelect
                category="Branch"
                chosen={branch}
                onChange={setBranch}
                options={options(
                  (st?.filters.branches ?? []).map((b) => ({
                    value: b ?? "default",
                    label: branchName(b),
                  })),
                  branch,
                )}
              />
            )}
            <FilterSelect
              category="Environment"
              chosen={ee}
              onChange={setEe}
              options={options(
                (st?.filters.ee_images ?? []).map((e) => ({ value: e, label: e })),
                ee,
              )}
            />
          </ToolbarGroup>
          {mayHaveSyncs && (
            <ToolbarItem>
              <Switch
                id="stats-syncs"
                label="Incl. sync jobs"
                isChecked={withSyncs}
                onChange={(_e, on) => setWithSyncs(on)}
              />
            </ToolbarItem>
          )}
          <PeriodPicker p={picked} id="stats" />
        </ToolbarContent>
      </Toolbar>
      {!valid && <Alert variant="warning" isInline isPlain title="Choose a start before the end" />}

      {stats.error && <Alert variant="danger" isInline isPlain title={stats.error} />}

      <div className="glodrik-kpis">
        <Kpi
          title="Job runs"
          value={String(st?.runs.current ?? "–")}
          compared={st?.runs ?? { current: null, previous: null }}
          delta={(c, pv) =>
            pv
              ? `${signed(Math.round((100 * (c - pv)) / pv), "%")} vs previous period`
              : `${signed(c)} vs previous period`
          }
          trend={days.map((d) => d.runs)}
        />
        <Kpi
          title="Success rate"
          value={
            st?.successful_percent.current != null
              ? `${st.successful_percent.current.toFixed(1)}%`
              : "–"
          }
          compared={st?.successful_percent ?? { current: null, previous: null }}
          better="up"
          delta={(c, pv) => `${signed(Math.round((c - pv) * 10) / 10)} percentage points`}
        />
        <Kpi
          title="Typical run"
          value={
            st?.median_duration.current != null ? formatSeconds(st.median_duration.current) : "–"
          }
          compared={st?.median_duration ?? { current: null, previous: null }}
          better="down"
          delta={(c, pv) =>
            c === pv
              ? "as before"
              : `${formatSeconds(Math.abs(c - pv))} ${c < pv ? "faster" : "slower"}`
          }
          trend={days.map((d) => d.median ?? 0)}
        />
        <Kpi
          title="Unique hosts"
          value={String(st?.hosts.current ?? "–")}
          compared={st?.hosts ?? { current: null, previous: null }}
          delta={(c, pv) => `${signed(c - pv)} host${Math.abs(c - pv) === 1 ? "" : "s"}`}
        />
      </div>

      {valid && (
        <ProjectCharts
          scope={scope}
          st={st}
          days={days}
          period={period}
          template={template}
          inventory={inventory}
          syncs={syncs}
        />
      )}

      {(p?.kind === "git" || sourced) && sy && (
        <section
          className="glodrik-panel glodrik-sync-health"
          aria-label={sourced ? "Source sync health" : "Repository sync health"}
        >
          <span className="glodrik-sync-health-title">
            <CodeBranchIcon /> {sourced ? "Source sync health" : "Repository sync health"}
          </span>
          <span>
            <strong>{sy.count}</strong> sync{sy.count === 1 ? "" : "s"}
          </span>
          <span
            className={
              sy.successful_percent === 100
                ? "glodrik-kpi-good"
                : sy.successful_percent !== null
                  ? "glodrik-kpi-bad"
                  : ""
            }
          >
            {sy.successful_percent !== null
              ? `${sy.successful_percent.toFixed(1)}% successful`
              : "none finished"}
          </span>
          <span>
            Median {sy.median_duration !== null ? formatSeconds(sy.median_duration) : "–"}
          </span>
          <span
            className="glodrik-sync-ticks"
            role="group"
            aria-label="Syncs in the period, oldest first"
          >
            {sy.recent.map((t) => (
              <Tooltip key={t.id} content={`${t.status}, ${formatTime(t.created_at)}`}>
                <Link
                  to={`/jobs/${t.id}`}
                  className={`glodrik-tick glodrik-tick-${t.status}`}
                  aria-label={`Sync ${t.status}`}
                />
              </Tooltip>
            ))}
          </span>
          {sy.last_failure && (
            <span className="glodrik-muted glodrik-small">
              Last failure:{" "}
              {sy.last_failure_job_id ? (
                <Link to={`/jobs/${sy.last_failure_job_id}`}>{sy.last_failure}</Link>
              ) : (
                sy.last_failure
              )}
            </span>
          )}
          <OpenListLink
            to={
              scope.kind !== "template" || !p
                ? "?tab=jobs&template=sync"
                : `/projects/${p.id}?tab=jobs&template=sync`
            }
            list="syncs"
            className="glodrik-sync-health-link"
          />
        </section>
      )}
    </div>
  );
}
