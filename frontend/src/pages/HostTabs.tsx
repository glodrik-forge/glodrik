// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A host page's tabs (Host.tsx), as the template's: the Details charts, Groups, Variables, Jobs and Statistics.
 * The charts are from the jobs it took part in (GET /inventories/{id}/hosts/{id}/jobs), its result in a job being
 * its worst there. */
import { useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import {
  Alert, Button, EmptyState, EmptyStateBody, Form, FormGroup, Label, Modal, ModalBody, ModalFooter, ModalHeader, Toolbar, ToolbarContent,
  ToolbarGroup, ToolbarItem,
} from "@patternfly/react-core";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api, can, type Counts, type Group, type Host, type HostJob, type Inventory } from "../api";
import { ChartCard, HBars, Lines, statusColors, TimeBars, useChartTokens } from "../charts";
import { dayList, DurationCard, isoDate, type Day } from "../components/ActivityCharts";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { MenuSelect } from "../components/FormCard";
import { RowMenu } from "../components/RowMenu";
import { FilterSelect } from "../components/FilterSelect";
import { formatDate, formatSeconds, formatTime, recentDays } from "../components/format";
import { PeriodPicker, usePeriod } from "../components/Period";
import { RESULT_LOOK, ResultLabels, split } from "../components/Results";
import { StatusLabel } from "../components/StatusLabel";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { VarsBlock } from "../components/VarsBlock";
import type { HostGroup } from "../groups";
import { LAST_RESULT_LABELS } from "../sources";
import { KindLink } from "../components/DetailCard";
import { Kpi, signed } from "./ProjectStats";

export type HostOutcome = "failed" | "unreachable" | "changed" | "ok";
/** Bottom to top in the bars, and the legend's order. */
const OUTCOMES: HostOutcome[] = ["ok", "changed", "unreachable", "failed"];
/** Its worst result in a job, as the hosts list's Last result. */
export const outcomeOf = (c: Counts): HostOutcome => (c.failed ? "failed" : c.unreachable ? "unreachable" : c.changed ? "changed" : "ok");
const failing = (c: Counts) => c.failed > 0 || c.unreachable > 0;
const plural = (n: number, noun: string) => `${n} ${noun}${n === 1 ? "" : "s"}`;
const RESULTS = ["ok", "changed", "failed", "ignored", "unreachable", "skipped"] as const;
/** The per-run charts show this many of the period's newest runs. */
const SHOWN_RUNS = 50;

const jobsPath = (inv: string, host: string, period?: { start: number; end: number }, limit = 1000) => {
  const q = new URLSearchParams({ limit: String(limit) });
  if (period) {
    q.set("start", new Date(period.start).toISOString());
    q.set("end", new Date(period.end).toISOString());
  }
  return `/inventories/${inv}/hosts/${host}/jobs?${q}`;
};

const quantile = (sorted: number[], q: number) => (sorted.length ? sorted[Math.max(0, Math.ceil(q * sorted.length) - 1)]! : null);

/** Per local day: its jobs with this host by outcome, and how long the host took (typical, 95%). */
type HostDay = Day & Record<HostOutcome, number>;
export function hostDays(rows: HostJob[], start: number, end: number): HostDay[] {
  const byDay = new Map<string, HostJob[]>();
  for (const r of rows) {
    const k = isoDate(new Date(r.job.created_at));
    byDay.set(k, [...(byDay.get(k) ?? []), r]);
  }
  return dayList(undefined, start, end).map((d) => {
    const of = byDay.get(d.key) ?? [];
    const durations = of.flatMap((r) => (r.duration === null ? [] : [r.duration])).sort((a, b) => a - b);
    const count = (o: HostOutcome) => of.filter((r) => outcomeOf(r) === o).length;
    return { ...d, runs: of.length, successful: of.filter((r) => !failing(r)).length, failed: count("failed"),
      unreachable: count("unreachable"), changed: count("changed"), ok: count("ok"),
      median: quantile(durations, 0.5), p95: quantile(durations, 0.95) };
  });
}

/** The jobs tab's URL for a day (and an outcome): the list narrowed to them. */
const jobsTab = (day: { start: number; end: number }, outcome?: string | null) =>
  `?${new URLSearchParams({ tab: "jobs", from: String(day.start), to: String(day.end), ...(outcome ? { result: outcome } : {}) })}`;

function OutcomesCard({ days, subtitle }: { days: HostDay[]; subtitle: string }) {
  const navigate = useNavigate();
  const colors = statusColors(useChartTokens());
  const series = OUTCOMES.map((k) => ({ key: k, label: LAST_RESULT_LABELS[k], color: colors[k]!, data: days.map((d) => d[k]) }));
  return (
    <ChartCard title="Results" subtitle={subtitle} link={{ to: jobsTab(days.length
      ? { start: days[0]!.start, end: days[days.length - 1]!.end } : { start: 0, end: 0 }), list: "jobs of this host" }}
      legend={series.map((x) => ({ key: x.key, label: x.label, color: x.color, value: x.data.reduce((a, b) => a + b, 0) }))}>
      <TimeBars label="This host's jobs per day by its worst result; select a bar for them" labels={days.map((d) => d.label)}
        series={series} height={136} onBarClick={(i, outcome) => { const d = days[i]; if (d) navigate(jobsTab(d, outcome)); }} />
    </ChartCard>
  );
}

/** The Details tab's charts, as the template's: the last 30 days' jobs on this host, by result and duration. */
export function HostActivity({ inventory, host, now }: { inventory: string; host: string; now: number }) {
  const span = recentDays(30, now);
  const jobs = useLoad((s) => api.get<HostJob[]>(jobsPath(inventory, host, span), s), [inventory, host, span.start, span.end]);
  const days = useMemo(() => hostDays(jobs.data ?? [], span.start, span.end), [jobs.data, span.start, span.end]);
  return (
    <>
      {jobs.error && <Alert variant="danger" isInline title={jobs.error} />}
      <div className="glodrik-stats-row glodrik-stats-row-two">
        <OutcomesCard days={days} subtitle="Last 30 days" />
        <DurationCard title="Duration" subtitle="Last 30 days" label="This host's typical duration per day" days={days} height={136} />
      </div>
    </>
  );
}

/** The host's variables as the inventory's Variables tab shows its own: what its jobs get (hostvars), then the
 * layers in Ansible's order, a later one replacing a variable whole: the inventory's group_vars/all, its groups'
 * that set any (groups.ts order) and its own. */
export function HostVariablesTab({ inventory, host, groups }: { inventory: Inventory; host: Host; groups: HostGroup[] }) {
  const all = inventory.vars_in_effect ?? inventory.vars;
  const withVars = groups.filter((g) => Object.keys(g.group.vars).length > 0);
  const effective = Object.assign({}, all, ...withVars.map((g) => g.group.vars), host.vars) as Record<string, unknown>;
  const own = host.sources.length ? `From ${host.sources.map((x) => x.name).join(", ")}${host.manual ? " and direct" : ""}` : "Direct";
  return (
    <div className="glodrik-card-grid">
      <VarsBlock title={`hostvars['${host.name}']`} subtitle="group_vars/all, its groups, then host_vars" vars={effective} />
      <div className="glodrik-card-column">
        <VarsBlock title="group_vars/all" subtitle={<Link to={`/inventories/${inventory.id}?tab=variables`}>Inventory</Link>} vars={all} />
        {withVars.map((g) => (
          <VarsBlock key={g.group.id} title={`group_vars/${g.group.name}`} vars={g.group.vars}
            subtitle={["Group", ...(g.group.priority !== null ? [`priority ${g.group.priority}`] : []), ...(g.via ? [`via ${g.via}`] : [])].join(" · ")} />
        ))}
        <VarsBlock title={`host_vars/${host.name}`} subtitle={own} vars={host.vars} />
      </div>
    </div>
  );
}

/** The jobs it took part in, newest first; a day and result from a chart (?from, ?to, ?result) narrow them. */
export function HostJobsTab({ inventory, host }: { inventory: string; host: Host }) {
  const [params, setParams] = useSearchParams();
  const from = Number(params.get("from")) || null, to = Number(params.get("to")) || null;
  const chosen = params.getAll("result").filter((r): r is HostOutcome => (OUTCOMES as string[]).includes(r));
  const period = from && to ? { start: from, end: to } : undefined;
  const jobs = useLoad((s) => api.get<HostJob[]>(jobsPath(inventory, host.id, period, period ? 1000 : 100), s),
    [inventory, host.id, from, to]);
  const all = jobs.data ?? [];
  const rows = chosen.length ? all.filter((r) => chosen.includes(outcomeOf(r))) : all;
  const { sorted, th } = useSort(rows, {
    job: (r) => r.job.number, status: (r) => r.job.status, created: (r) => -new Date(r.job.created_at).getTime(),
    results: (r) => r.failed + r.unreachable, duration: (r) => r.duration,
  });
  const paging = usePaging(sorted);
  const set = (change: (p: URLSearchParams) => void) => {
    const next = new URLSearchParams(params);
    change(next);
    setParams(next, { replace: true });
  };
  const setResults = (rs: string[]) => set((p) => { p.delete("result"); for (const r of rs) p.append("result", r); });
  const clearPeriod = () => set((p) => { p.delete("from"); p.delete("to"); });
  const day = period && period.end - period.start <= 864e5 + 36e5;
  return (
    <>
      {jobs.error && <Alert variant="danger" isInline title={jobs.error} />}
      <Toolbar clearAllFilters={() => set((p) => { p.delete("from"); p.delete("to"); p.delete("result"); })}>
        <ToolbarContent alignItems="center">
          <ToolbarGroup variant="filter-group">
            <FilterSelect category="Result" chosen={chosen} onChange={setResults}
              options={OUTCOMES.map((k) => ({ value: k, label: LAST_RESULT_LABELS[k] }))} />
          </ToolbarGroup>
          {period && (
            <ToolbarItem>
              <Label onClose={clearPeriod} closeBtnAriaLabel="Show every day">
                {day ? formatDate(new Date(period.start)) : `${formatDate(new Date(period.start))} – ${formatDate(new Date(period.end - 1))}`}
              </Label>
            </ToolbarItem>
          )}
        </ToolbarContent>
      </Toolbar>
      {jobs.data && !all.length && !period ? (
        <EmptyState titleText="No jobs yet" headingLevel="h3">
          <EmptyStateBody>
            Jobs show up here a few seconds after they finish. Delegated tasks count for the host they run for, as in
            Ansible's recap.
          </EmptyStateBody>
        </EmptyState>
      ) : (
        <div className="glodrik-panel">
          <Table aria-label="Jobs of this host" variant="compact">
            <Thead>
              <Tr><Th sort={th("job")}>Job</Th><Th sort={th("status")}>Status</Th><Th sort={th("created")}>Created</Th><Th sort={th("results")} modifier="wrap">Results on this host</Th>
                <Th sort={th("duration")} modifier="fitContent">Duration</Th></Tr>
            </Thead>
            <Tbody>
              {paging.shown.map((r) => (
                <Tr key={r.job.id}>
                  <Td dataLabel="Job">
                    <Link to={`/jobs/${r.job.id}?host=${encodeURIComponent(r.host)}`} className="glodrik-name-link">{r.job.template_name}</Link>
                  </Td>
                  <Td dataLabel="Status"><StatusLabel status={r.job.status} /></Td>
                  <Td dataLabel="Created">{formatTime(r.job.created_at)}</Td>
                  <Td dataLabel="Results on this host"><ResultLabels counts={r} /></Td>
                  <Td dataLabel="Duration" className="glodrik-number">{formatSeconds(r.duration)}</Td>
                </Tr>
              ))}
              {jobs.data && !rows.length && (
                <Tr><Td colSpan={5}><span className="glodrik-muted">No job matches</span></Td></Tr>
              )}
            </Tbody>
          </Table>
        </div>
      )}
      {rows.length > 0 && (
        <TableFooter {...paging.footer}
          notes={!period && all.length >= 100 ? "The newest 100 jobs of this host" : undefined} />
      )}
    </>
  );
}

/** The period's newest runs (oldest first): its results in each, and how long it took; a bar opens that job
 * with only this host's output. */
function RunCharts({ host, rows }: { host: string; rows: HostJob[] }) {
  const navigate = useNavigate();
  const t = useChartTokens();
  const colors = statusColors(t);
  const runs = useMemo(() => rows.slice(0, SHOWN_RUNS).reverse(), [rows]);
  const labels = runs.map((r) => formatDate(r.job.created_at, { year: false }));
  const titles = runs.map((r) => `#${r.job.number} ${r.job.template_name}, ${formatTime(r.job.created_at)}`);
  const results = useMemo(() => RESULTS.map((k) => ({
    key: k, label: RESULT_LOOK[k].label, color: colors[k]!, data: runs.map((r) => split(r)[k]),
  })).filter((x) => x.data.some((n) => n > 0)), [runs, colors]);
  const durations = useMemo(() => [{ key: "duration", label: "Duration", color: t.accent, data: runs.map((r) => r.duration as number) }],
    [runs, t]);
  const open = (i: number) => {
    const r = runs[i];
    if (r) navigate(`/jobs/${r.job.id}?host=${encodeURIComponent(host)}`);
  };
  const title = `Last ${plural(runs.length, "run")}`;
  return (
    <div className="glodrik-stats-row glodrik-stats-row-wide">
      <ChartCard title={`Task results · ${title}`} legend={results.map((x) => ({ key: x.key, label: x.label, color: x.color }))}>
        <TimeBars label="Task results on this host per run; select a run for its output" labels={labels} titles={titles}
          series={results} height={190} onBarClick={(i) => open(i)} />
      </ChartCard>
      <ChartCard title={`Duration · ${title}`}>
        <Lines label="This host's duration per run" labels={labels} titles={titles} series={durations} height={190}
          format={(n) => formatSeconds(n)} />
      </ChartCard>
    </div>
  );
}

/** Its templates with the most jobs on it, by result; a bar opens the template. */
function TemplatesCard({ rows }: { rows: HostJob[] }) {
  const navigate = useNavigate();
  const colors = statusColors(useChartTokens());
  const top = useMemo(() => {
    const by = new Map<string, { id: string | null; name: string; rows: HostJob[] }>();
    for (const r of rows) {
      const k = r.job.template_id ?? r.job.template_name;
      const e = by.get(k) ?? { id: r.job.template_id, name: r.job.template_name, rows: [] };
      e.rows.push(r);
      by.set(k, e);
    }
    return [...by.values()].sort((a, b) => b.rows.length - a.rows.length || a.name.localeCompare(b.name)).slice(0, 8);
  }, [rows]);
  const series = OUTCOMES.map((k) => ({ key: k, label: LAST_RESULT_LABELS[k], color: colors[k]!,
    data: top.map((x) => x.rows.filter((r) => outcomeOf(r) === k).length) }));
  return (
    <ChartCard title="Templates" subtitle="With the most jobs on this host"
      legend={series.map((x) => ({ key: x.key, label: x.label, color: x.color }))}>
      {top.length ? (
        <HBars label="This host's jobs per template by its worst result; select one for the template" categories={top.map((x) => x.name)}
          series={series} height={Math.max(80, top.length * 26)}
          onBarClick={(i) => { const x = top[i]; if (x?.id) navigate(`/templates/${x.id}`); }} />
      ) : <p className="glodrik-muted">No jobs in this period</p>}
    </ChartCard>
  );
}

/** Its Statistics tab, as the template's: the period's figures against the one before, per day, per run and per
 * template. */
export function HostStatsTab({ inventory, host }: { inventory: string; host: Host }) {
  const picked = usePeriod();
  const { period, valid } = picked;
  const span = period.end - period.start;
  const jobs = useLoad((s) => (valid ? api.get<HostJob[]>(jobsPath(inventory, host.id, { start: period.start - span, end: period.end }), s)
    : Promise.resolve(undefined)), [inventory, host.id, period.start, period.end, valid]);
  const all = jobs.data ?? [];
  const at = (r: HostJob) => new Date(r.job.created_at).getTime();
  const current = all.filter((r) => at(r) >= period.start);
  const previous = all.filter((r) => at(r) < period.start);
  const days = useMemo(() => hostDays(current, period.start, period.end), [current, period.start, period.end]);
  const figures = (rows: HostJob[]) => {
    const durations = rows.flatMap((r) => (r.duration === null ? [] : [r.duration])).sort((a, b) => a - b);
    return { runs: rows.length, clean: rows.length ? (100 * rows.filter((r) => !failing(r)).length) / rows.length : null,
      median: quantile(durations, 0.5), changed: rows.filter((r) => r.changed > 0).length };
  };
  const cur = jobs.data ? figures(current) : null, prev = jobs.data ? figures(previous) : null;
  const compared = (k: "runs" | "clean" | "median" | "changed") => ({ current: cur?.[k] ?? null, previous: prev && prev.runs ? prev[k] : null });
  return (
    <div className="glodrik-stats">
      <Toolbar className="glodrik-stats-toolbar">
        <ToolbarContent alignItems="center">
          <PeriodPicker p={picked} id="host-stats" />
        </ToolbarContent>
      </Toolbar>
      {!valid && <Alert variant="warning" isInline isPlain title="Choose a start before the end" />}
      {jobs.error && <Alert variant="danger" isInline isPlain title={jobs.error} />}
      {all.length >= 1000 && <Alert variant="info" isInline isPlain title="Counts the newest 1000 jobs of this period and the one before" />}
      <div className="glodrik-kpis">
        <Kpi title="Jobs" value={String(cur?.runs ?? "–")} compared={compared("runs")}
          delta={(c, pv) => (pv ? `${signed(Math.round((100 * (c - pv)) / pv), "%")} vs previous period` : `${signed(c)} vs previous period`)}
          trend={days.map((d) => d.runs)} />
        <Kpi title="Without failures" value={cur?.clean != null ? `${cur.clean.toFixed(1)}%` : "–"} compared={compared("clean")} better="up"
          delta={(c, pv) => `${signed(Math.round((c - pv) * 10) / 10)} percentage points`} />
        <Kpi title="Typical duration" value={cur?.median != null ? formatSeconds(cur.median) : "–"} compared={compared("median")} better="down"
          delta={(c, pv) => (c === pv ? "as before" : `${formatSeconds(Math.abs(c - pv))} ${c < pv ? "faster" : "slower"}`)}
          trend={days.map((d) => d.median ?? 0)} />
        <Kpi title="Jobs with changes" value={String(cur?.changed ?? "–")} compared={compared("changed")}
          delta={(c, pv) => `${signed(c - pv)} vs previous period`} trend={days.map((d) => d.changed)} />
      </div>
      {valid && (
        <>
          <div className="glodrik-stats-row glodrik-stats-row-two">
            <OutcomesCard days={days} subtitle="Per day" />
            <DurationCard title="Duration" subtitle="Per day" label="This host's typical duration per day" days={days} />
          </div>
          {current.length > 0 && <RunCharts host={host.name} rows={current} />}
          <TemplatesCard rows={current} />
        </>
      )}
    </div>
  );
}

/** Where an inventory group opens: its form for those who may edit the inventory, else the inventory's Groups tab
 * searched for it (groups have no page of their own). */
export const groupLink = (inventory: Inventory, g: Group) => (can(inventory, "edit")
  ? `/inventories/${inventory.id}/groups/${g.id}/edit`
  : `/inventories/${inventory.id}?${new URLSearchParams({ tab: "groups", find: g.name })}`);

/** A group's direct members with the host in or out (memberships are the groups', by host name). */
const setMember = (inventory: Inventory, g: Group, host: string, member: boolean) => {
  const direct = g.hosts.filter((h) => !g.sourced_hosts.includes(h) && h !== host);
  return api.patch(`/inventories/${inventory.id}/groups/${g.id}`, { hosts: member ? [...direct, host] : direct });
};

/** The groups it's in, in the order their variables apply (groups.ts): directly, or through a child group; and
 * how it got in (a source, or direct). Join group adds it to one in a small dialog; a row's "⋮" leaves one. */
export function HostGroupsTab({ inventory, host, groups, inGroups, onChange }: {
  inventory: Inventory; host: Host; groups: Group[]; inGroups: HostGroup[]; onChange: () => void;
}) {
  const [joining, setJoining] = useState(false);
  const [leaving, setLeaving] = useState<Group | null>(null);
  const mayEdit = can(inventory, "edit");
  const sourced = (g: Group) => g.sourced_hosts.includes(host.name);
  return (
    <>
      <div className="glodrik-panel">
        {mayEdit && (
          <Toolbar>
            <ToolbarContent>
              <ToolbarItem align={{ default: "alignEnd" }}>
                <Button icon={<PlusIcon />} onClick={() => setJoining(true)}>Join group</Button>
              </ToolbarItem>
            </ToolbarContent>
          </Toolbar>
        )}
        {!inGroups.length ? (
          <EmptyState titleText="In no group" headingLevel="h3" />
        ) : (
          <Table aria-label="Groups of this host" variant="compact">
            <Thead><Tr><Th>Group</Th><Th className="glodrik-number">Priority</Th><Th>Member</Th><Th>From</Th>
              {mayEdit && <Th screenReaderText="Actions" />}</Tr></Thead>
            <Tbody>
              {inGroups.map((x) => (
                <Tr key={x.group.id}>
                  <Td dataLabel="Group"><KindLink kind="inventory" to={groupLink(inventory, x.group)} className="glodrik-name-link">{x.group.name}</KindLink></Td>
                  <Td dataLabel="Priority" className="glodrik-number">{x.group.priority ?? <span className="glodrik-muted">–</span>}</Td>
                  <Td dataLabel="Member">{x.via ? <>through <span className="glodrik-mono">{x.via}</span></> : "directly"}</Td>
                  <Td dataLabel="From">
                    {x.via ? <span className="glodrik-muted">–</span>
                      : sourced(x.group) ? <span className="glodrik-tags">{x.group.sources.map((s) =>
                        <span key={s.id} className="glodrik-tag glodrik-mono">{s.name}</span>)}</span>
                        : <span className="glodrik-muted">Direct</span>}
                  </Td>
                  {mayEdit && (
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowMenu name={x.group.name} items={[{ label: "Leave group", danger: true, onClick: () => setLeaving(x.group),
                        disabled: x.via ? `Through its child group ${x.via}: leave that one`
                          : sourced(x.group) ? "A source put it there: change it in git" : false }]} />
                    </Td>
                  )}
                </Tr>
              ))}
            </Tbody>
          </Table>
        )}
      </div>
      {joining && <JoinGroupModal inventory={inventory} host={host}
        groups={groups.filter((g) => !g.hosts.includes(host.name))} onClose={() => setJoining(false)}
        onDone={() => { setJoining(false); onChange(); }} />}
      {leaving && (
        <ConfirmModal title="Leave group?" confirm="Leave group" onClose={() => setLeaving(null)}
          action={() => setMember(inventory, leaving, host.name, false)} onDone={() => { setLeaving(null); onChange(); }}>
          <DialogObject kind="inventory" label="Group" name={leaving.name} detail={`${host.name} leaves it`} />
        </ConfirmModal>
      )}
    </>
  );
}

/** Adds the host to one group it isn't in directly. */
function JoinGroupModal({ inventory, host, groups, onClose, onDone }: {
  inventory: Inventory; host: Host; groups: Group[]; onClose: () => void; onDone: () => void;
}) {
  const [chosen, setChosen] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const group = groups.find((g) => g.id === chosen);

  async function join(e: React.FormEvent) {
    e.preventDefault();
    if (!group || busy) return;
    setBusy(true);
    setError(null);
    try {
      await setMember(inventory, group, host.name, true);
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <Modal variant="small" isOpen onClose={busy ? undefined : onClose} aria-labelledby="join-group-title">
      <ModalHeader title="Join group" labelId="join-group-title" />
      <ModalBody className="glodrik-dialog-body">
        <Form id="join-group-form" onSubmit={join}>
          {error && <Alert variant="danger" isInline title={error} />}
          <DialogObject kind="host" label="Host" name={host.name} />
          <FormGroup label="Group" isRequired fieldId="join-group">
            <MenuSelect id="join-group" value={chosen} onChange={setChosen} filter={groups.length > 10} isDisabled={!groups.length}
              placeholder={groups.length ? "Choose a group" : "In every group already"}
              options={groups.map((g) => ({ value: g.id, label: g.name }))} />
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>Cancel</Button>
        <Button type="submit" form="join-group-form" icon={<PlusIcon />} isLoading={busy} isDisabled={busy || !group}>Join group</Button>
      </ModalFooter>
    </Modal>
  );
}
