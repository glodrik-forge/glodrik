// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** What a host's and a group's pages share (Host.tsx, InventoryGroup.tsx), laid out as a template's: the Details
 * charts, the Jobs and Statistics tabs (from their jobs, entryRuns.ts), the membership lists' dialog to add one
 * (Join group, Add host, Add child group) and the group links. */

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  Form,
  FormGroup,
  Label,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
} from "@patternfly/react-core";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { api, type Group, type GroupJob, type HostJob, type Inventory } from "../api";
import { ChartCard, HBars, Lines, statusColors, TimeBars, useChartTokens } from "../charts";
import { DurationCard } from "../components/ActivityCharts";
import { DialogObject } from "../components/ConfirmModal";
import { FilterSelect } from "../components/FilterSelect";
import { MenuSelect } from "../components/FormCard";
import { formatDate, formatSeconds, formatTime, recentDays } from "../components/format";
import { PeriodPicker, usePeriod } from "../components/Period";
import { RESULT_LOOK, ResultLabels, split } from "../components/Results";
import { StatusLabel } from "../components/StatusLabel";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import {
  byTemplate,
  type Entry,
  entryName,
  entryNoun,
  fromGroupJob,
  fromHostJob,
  type HostOutcome,
  OUTCOMES,
  type Run,
  type RunDay,
  runDays,
  runFigures,
  runsPath,
} from "../entryRuns";
import type { IconKind } from "../kindIcons";
import { LAST_RESULT_LABELS } from "../sources";
import { Kpi, signed } from "./ProjectStats";

const plural = (n: number, noun: string) => `${n} ${noun}${n === 1 ? "" : "s"}`;
const RESULTS = ["ok", "changed", "failed", "ignored", "unreachable", "skipped"] as const;
/** The per-run charts show this many of the period's newest runs. */
const SHOWN_RUNS = 50;

/** A group's page. */
export const groupPage = (inventory: string, g: { id: string }) =>
  `/inventories/${inventory}/groups/${g.id}`;

/** A group or a host's member groups as the API names them; changes go to the group (memberships are its). */
export const setMembers = (
  inventory: Inventory,
  g: Group,
  change: { hosts?: string[]; children?: string[] },
) => api.patch(`/inventories/${inventory.id}/groups/${g.id}`, change);
/** A group's direct members of one kind with one in or out (those a source put there stay, by the API). */
export function withMember(
  g: Group,
  kind: "hosts" | "children",
  name: string,
  member: boolean,
): string[] {
  const own = g[kind].filter(
    (x) => !(kind === "hosts" ? g.sourced_hosts : g.sourced_children).includes(x) && x !== name,
  );
  return member ? [...own, name] : own;
}

function useRuns(
  e: Entry,
  period: { start: number; end: number } | undefined,
  limit: number,
  enabled = true,
) {
  const path = runsPath(e, period, limit);
  return useLoad(
    (s): Promise<Run[] | undefined> =>
      !enabled
        ? Promise.resolve(undefined)
        : e.kind === "host"
          ? api.get<HostJob[]>(path, s).then((rs) => rs.map(fromHostJob))
          : api.get<GroupJob[]>(path, s).then((rs) => rs.map(fromGroupJob)),
    [path, enabled],
  );
}

/** The jobs tab's URL for a day (and an outcome): the list narrowed to them. */
const jobsTab = (day: { start: number; end: number }, outcome?: string | null) =>
  `?${new URLSearchParams({ tab: "jobs", from: String(day.start), to: String(day.end), ...(outcome ? { result: outcome } : {}) })}`;

function OutcomesCard({ e, days, subtitle }: { e: Entry; days: RunDay[]; subtitle: string }) {
  const navigate = useNavigate();
  const colors = statusColors(useChartTokens());
  const series = OUTCOMES.map((k) => ({
    key: k,
    label: LAST_RESULT_LABELS[k],
    color: colors[k]!,
    data: days.map((d) => d[k]),
  }));
  const span = days.length
    ? { start: days[0]!.start, end: days[days.length - 1]!.end }
    : { start: 0, end: 0 };
  const worst = e.kind === "host" ? "its worst result" : "its hosts' worst result";
  return (
    <ChartCard
      title="Results"
      subtitle={subtitle}
      link={{ to: jobsTab(span), list: `jobs of ${entryNoun(e)}` }}
      legend={series.map((x) => ({
        key: x.key,
        label: x.label,
        color: x.color,
        value: x.data.reduce((a, b) => a + b, 0),
      }))}
    >
      <TimeBars
        label={`Jobs of ${entryNoun(e)} per day by ${worst}; select a bar for them`}
        labels={days.map((d) => d.label)}
        series={series}
        height={136}
        onBarClick={(i, outcome) => {
          const d = days[i];
          if (d) navigate(jobsTab(d, outcome));
        }}
      />
    </ChartCard>
  );
}

const durationLabel = (e: Entry) =>
  e.kind === "host"
    ? "This host's typical duration per day"
    : "Its slowest host's typical duration per day";

/** The Details tab's charts, as the template's: the last 30 days' jobs, by result and duration. */
export function EntryActivity({ e, now }: { e: Entry; now: number }) {
  const span = recentDays(30, now);
  const runs = useRuns(e, span, 1000);
  const days = useMemo(
    () => runDays(runs.data ?? [], span.start, span.end),
    [runs.data, span.start, span.end],
  );
  return (
    <>
      {runs.error && <Alert variant="danger" isInline title={runs.error} />}
      <div className="glodrik-stats-row glodrik-stats-row-two">
        <OutcomesCard e={e} days={days} subtitle="Last 30 days" />
        <DurationCard
          title="Duration"
          subtitle="Last 30 days"
          label={durationLabel(e)}
          days={days}
          height={136}
        />
      </div>
    </>
  );
}

/** A group's hosts in a job by their worst result, as badges in the results' colours. */
function OutcomeLabels({ hosts }: { hosts: Record<HostOutcome, number> }) {
  const parts = [...OUTCOMES].reverse().filter((k) => hosts[k] > 0);
  return (
    <span className="glodrik-result-badges">
      {parts.map((k) => (
        <span key={k} className={`glodrik-badge glodrik-badge-compact glodrik-result-${k}`}>
          {LAST_RESULT_LABELS[k]} {hosts[k]}
        </span>
      ))}
    </span>
  );
}

/** The jobs it took part in, newest first; a day and result from a chart (?from, ?to, ?result) narrow them. */
export function EntryJobsTab({ e }: { e: Entry }) {
  const [params, setParams] = useSearchParams();
  const from = Number(params.get("from")) || null,
    to = Number(params.get("to")) || null;
  const chosen = params
    .getAll("result")
    .filter((r): r is HostOutcome => (OUTCOMES as string[]).includes(r));
  const period = from && to ? { start: from, end: to } : undefined;
  const runs = useRuns(e, period, period ? 1000 : 100);
  const all = runs.data ?? [];
  const rows = chosen.length ? all.filter((r) => chosen.includes(r.outcome)) : all;
  const { sorted, th } = useSort(rows, {
    job: (r) => r.job.number,
    status: (r) => r.job.status,
    created: (r) => -new Date(r.job.created_at).getTime(),
    results: (r) => OUTCOMES.indexOf(r.outcome),
    duration: (r) => r.duration,
  });
  const paging = usePaging(sorted);
  const set = (change: (p: URLSearchParams) => void) => {
    const next = new URLSearchParams(params);
    change(next);
    setParams(next, { replace: true });
  };
  const setResults = (rs: string[]) =>
    set((p) => {
      p.delete("result");
      for (const r of rs) p.append("result", r);
    });
  const day = period && period.end - period.start <= 864e5 + 36e5;
  const results = e.kind === "host" ? "Results on this host" : "Its hosts";
  const name = entryName(e);
  return (
    <>
      {runs.error && <Alert variant="danger" isInline title={runs.error} />}
      <Toolbar
        clearAllFilters={() =>
          set((p) => {
            p.delete("from");
            p.delete("to");
            p.delete("result");
          })
        }
      >
        <ToolbarContent alignItems="center">
          <ToolbarGroup variant="filter-group">
            <FilterSelect
              category="Result"
              chosen={chosen}
              onChange={setResults}
              options={OUTCOMES.map((k) => ({ value: k, label: LAST_RESULT_LABELS[k] }))}
            />
          </ToolbarGroup>
          {period && (
            <ToolbarItem>
              <Label
                onClose={() =>
                  set((p) => {
                    p.delete("from");
                    p.delete("to");
                  })
                }
                closeBtnAriaLabel="Show every day"
              >
                {day
                  ? formatDate(new Date(period.start))
                  : `${formatDate(new Date(period.start))} – ${formatDate(new Date(period.end - 1))}`}
              </Label>
            </ToolbarItem>
          )}
        </ToolbarContent>
      </Toolbar>
      {runs.data && !all.length && !period ? (
        <EmptyState titleText="No jobs yet" headingLevel="h3">
          <EmptyStateBody>
            Jobs show up here a few seconds after they finish. Delegated tasks count for the host
            they run for, as in Ansible's recap.
          </EmptyStateBody>
        </EmptyState>
      ) : (
        <div className="glodrik-panel">
          <Table aria-label={`Jobs of ${entryNoun(e)}`} variant="compact">
            <Thead>
              <Tr>
                <Th sort={th("job")}>Job</Th>
                <Th sort={th("status")}>Status</Th>
                <Th sort={th("created")}>Created</Th>
                <Th sort={th("results")} modifier="wrap">
                  {results}
                </Th>
                <Th sort={th("duration")} modifier="fitContent">
                  Duration
                </Th>
              </Tr>
            </Thead>
            <Tbody>
              {paging.shown.map((r) => (
                <Tr key={r.job.id}>
                  <Td dataLabel="Job">
                    <Link
                      to={
                        e.kind === "host"
                          ? `/jobs/${r.job.id}?host=${encodeURIComponent(name)}`
                          : `/jobs/${r.job.id}`
                      }
                      className="glodrik-name-link"
                    >
                      {r.job.template_name}
                    </Link>
                  </Td>
                  <Td dataLabel="Status">
                    <StatusLabel status={r.job.status} />
                  </Td>
                  <Td dataLabel="Created">{formatTime(r.job.created_at)}</Td>
                  <Td dataLabel={results}>
                    {r.tasks ? (
                      <ResultLabels counts={r.tasks} />
                    ) : (
                      r.hosts && <OutcomeLabels hosts={r.hosts} />
                    )}
                  </Td>
                  <Td dataLabel="Duration" className="glodrik-number">
                    {formatSeconds(r.duration)}
                  </Td>
                </Tr>
              ))}
              {runs.data && !rows.length && (
                <Tr>
                  <Td colSpan={5}>
                    <span className="glodrik-muted">No job matches</span>
                  </Td>
                </Tr>
              )}
            </Tbody>
          </Table>
        </div>
      )}
      {rows.length > 0 && (
        <TableFooter
          {...paging.footer}
          notes={
            !period && all.length >= 100 ? `The newest 100 jobs of ${entryNoun(e)}` : undefined
          }
        />
      )}
    </>
  );
}

/** The period's newest runs (oldest first): a host's task results or a group's hosts by result in each, and how long
 * it took; a bar opens that job (a host's: with only its output). */
function RunCharts({ e, rows }: { e: Entry; rows: Run[] }) {
  const navigate = useNavigate();
  const t = useChartTokens();
  const colors = statusColors(t);
  const runs = useMemo(() => rows.slice(0, SHOWN_RUNS).reverse(), [rows]);
  const labels = runs.map((r) => formatDate(r.job.created_at, { year: false }));
  const titles = runs.map(
    (r) => `#${r.job.number} ${r.job.template_name}, ${formatTime(r.job.created_at)}`,
  );
  const series = useMemo(
    () =>
      (e.kind === "host"
        ? RESULTS.map((k) => ({
            key: k,
            label: RESULT_LOOK[k].label,
            color: colors[k]!,
            data: runs.map((r) => (r.tasks ? split(r.tasks)[k] : 0)),
          }))
        : OUTCOMES.map((k) => ({
            key: k,
            label: LAST_RESULT_LABELS[k],
            color: colors[k]!,
            data: runs.map((r) => r.hosts?.[k] ?? 0),
          }))
      ).filter((x) => x.data.some((n) => n > 0)),
    [e.kind, runs, colors],
  );
  const durations = useMemo(
    () => [
      {
        key: "duration",
        label: "Duration",
        color: t.accent,
        data: runs.map((r) => r.duration as number),
      },
    ],
    [runs, t],
  );
  const open = (i: number) => {
    const r = runs[i];
    if (r)
      navigate(
        e.kind === "host"
          ? `/jobs/${r.job.id}?host=${encodeURIComponent(entryName(e))}`
          : `/jobs/${r.job.id}`,
      );
  };
  const title = `Last ${plural(runs.length, "run")}`;
  return (
    <div className="glodrik-stats-row glodrik-stats-row-wide">
      <ChartCard
        title={`${e.kind === "host" ? "Task results" : "Hosts"} · ${title}`}
        legend={series.map((x) => ({ key: x.key, label: x.label, color: x.color }))}
      >
        <TimeBars
          label={
            e.kind === "host"
              ? "Task results on this host per run; select a run for its output"
              : "This group's hosts per run by their worst result; select a run for its job"
          }
          labels={labels}
          titles={titles}
          series={series}
          height={190}
          onBarClick={(i) => open(i)}
        />
      </ChartCard>
      <ChartCard title={`Duration · ${title}`}>
        <Lines
          label={
            e.kind === "host"
              ? "This host's duration per run"
              : "Its slowest host's duration per run"
          }
          labels={labels}
          titles={titles}
          series={durations}
          height={190}
          format={(n) => formatSeconds(n)}
        />
      </ChartCard>
    </div>
  );
}

/** Its templates with the most jobs, by outcome; a bar opens the template. */
function TemplatesCard({ e, rows }: { e: Entry; rows: Run[] }) {
  const navigate = useNavigate();
  const colors = statusColors(useChartTokens());
  const top = useMemo(() => byTemplate(rows), [rows]);
  const series = OUTCOMES.map((k) => ({
    key: k,
    label: LAST_RESULT_LABELS[k],
    color: colors[k]!,
    data: top.map((x) => x.runs.filter((r) => r.outcome === k).length),
  }));
  return (
    <ChartCard
      title="Templates"
      subtitle={`With the most jobs on ${entryNoun(e)}`}
      legend={series.map((x) => ({ key: x.key, label: x.label, color: x.color }))}
    >
      {top.length ? (
        <HBars
          label={`Jobs of ${entryNoun(e)} per template by result; select one for the template`}
          categories={top.map((x) => x.name)}
          series={series}
          height={Math.max(80, top.length * 26)}
          onBarClick={(i) => {
            const x = top[i];
            if (x?.id) navigate(`/templates/${x.id}`);
          }}
        />
      ) : (
        <p className="glodrik-muted">No jobs in this period</p>
      )}
    </ChartCard>
  );
}

/** Its Statistics tab, as the template's: the period's figures against the one before, per day, per run and per
 * template. */
export function EntryStatsTab({ e }: { e: Entry }) {
  const picked = usePeriod();
  const { period, valid } = picked;
  const span = period.end - period.start;
  const runs = useRuns(e, { start: period.start - span, end: period.end }, 1000, valid);
  const all = runs.data ?? [];
  const at = (r: Run) => new Date(r.job.created_at).getTime();
  const current = all.filter((r) => at(r) >= period.start);
  const previous = all.filter((r) => at(r) < period.start);
  const days = useMemo(
    () => runDays(current, period.start, period.end),
    [current, period.start, period.end],
  );
  const cur = runs.data ? runFigures(current) : null,
    prev = runs.data ? runFigures(previous) : null;
  const compared = (k: "runs" | "clean" | "median" | "changed") => ({
    current: cur?.[k] ?? null,
    previous: prev && prev.runs ? prev[k] : null,
  });
  return (
    <div className="glodrik-stats">
      <Toolbar className="glodrik-stats-toolbar">
        <ToolbarContent alignItems="center">
          <PeriodPicker p={picked} id={`${e.kind}-stats`} />
        </ToolbarContent>
      </Toolbar>
      {!valid && <Alert variant="warning" isInline isPlain title="Choose a start before the end" />}
      {runs.error && <Alert variant="danger" isInline isPlain title={runs.error} />}
      {all.length >= 1000 && (
        <Alert
          variant="info"
          isInline
          isPlain
          title="Counts the newest 1000 jobs of this period and the one before"
        />
      )}
      <div className="glodrik-kpis">
        <Kpi
          title="Jobs"
          value={String(cur?.runs ?? "–")}
          compared={compared("runs")}
          delta={(c, pv) =>
            pv
              ? `${signed(Math.round((100 * (c - pv)) / pv), "%")} vs previous period`
              : `${signed(c)} vs previous period`
          }
          trend={days.map((d) => d.runs)}
        />
        <Kpi
          title="Without failures"
          value={cur?.clean != null ? `${cur.clean.toFixed(1)}%` : "–"}
          compared={compared("clean")}
          better="up"
          delta={(c, pv) => `${signed(Math.round((c - pv) * 10) / 10)} percentage points`}
        />
        <Kpi
          title="Typical duration"
          value={cur?.median != null ? formatSeconds(cur.median) : "–"}
          compared={compared("median")}
          better="down"
          delta={(c, pv) =>
            c === pv
              ? "as before"
              : `${formatSeconds(Math.abs(c - pv))} ${c < pv ? "faster" : "slower"}`
          }
          trend={days.map((d) => d.median ?? 0)}
        />
        <Kpi
          title="Jobs with changes"
          value={String(cur?.changed ?? "–")}
          compared={compared("changed")}
          delta={(c, pv) => `${signed(c - pv)} vs previous period`}
          trend={days.map((d) => d.changed)}
        />
      </div>
      {valid && (
        <>
          <div className="glodrik-stats-row glodrik-stats-row-two">
            <OutcomesCard e={e} days={days} subtitle="Per day" />
            <DurationCard
              title="Duration"
              subtitle="Per day"
              label={durationLabel(e)}
              days={days}
            />
          </div>
          {current.length > 0 && <RunCharts e={e} rows={current} />}
          <TemplatesCard e={e} rows={current} />
        </>
      )}
    </div>
  );
}

/** A membership list (a host's groups, a group's hosts, parents and children): Add above it (what its dialog does),
 * the rows, an empty state, the shared footer below. */
export function MemberPanel({
  add,
  empty,
  footer,
  children,
}: {
  add?: { label: string; onClick: () => void };
  empty: string | null;
  footer: React.ComponentProps<typeof TableFooter>;
  children: React.ReactNode;
}) {
  return (
    <>
      <div className="glodrik-panel">
        {add && (
          <Toolbar>
            <ToolbarContent>
              <ToolbarItem align={{ default: "alignEnd" }}>
                <Button icon={<PlusIcon />} onClick={add.onClick}>
                  {add.label}
                </Button>
              </ToolbarItem>
            </ToolbarContent>
          </Toolbar>
        )}
        {empty ? <EmptyState titleText={empty} headingLevel="h3" /> : children}
      </div>
      {!empty && <TableFooter {...footer} />}
    </>
  );
}

/** Adds one to a membership list (Join group, Add host, Add child group): the object it's about, a menu of what
 * can be added, the action. */
export function AddMemberDialog({
  title,
  about,
  field,
  options,
  onAdd,
  onClose,
  onDone,
}: {
  title: string;
  about: { kind: IconKind; label: string; name: string };
  field: string;
  options: { value: string; label: string }[];
  onAdd: (value: string) => Promise<unknown>;
  onClose: () => void;
  onDone: () => void;
}) {
  const [chosen, setChosen] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function add(ev: React.FormEvent) {
    ev.preventDefault();
    if (!chosen || busy) return;
    setBusy(true);
    setError(null);
    try {
      await onAdd(chosen);
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <Modal
      variant="small"
      isOpen
      onClose={busy ? undefined : onClose}
      aria-labelledby="add-member-dialog-title"
    >
      <ModalHeader title={title} labelId="add-member-dialog-title" />
      <ModalBody className="glodrik-dialog-body">
        <Form id="add-member-dialog-form" onSubmit={add}>
          {error && <Alert variant="danger" isInline title={error} />}
          <DialogObject kind={about.kind} label={about.label} name={about.name} />
          <FormGroup label={field} isRequired fieldId="add-member-choice">
            <MenuSelect
              id="add-member-choice"
              value={chosen}
              onChange={setChosen}
              filter={options.length > 10}
              isDisabled={!options.length}
              placeholder={options.length ? undefined : "None left to add"}
              options={options}
            />
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          form="add-member-dialog-form"
          icon={<PlusIcon />}
          isLoading={busy}
          isDisabled={busy || !chosen}
        >
          {title}
        </Button>
      </ModalFooter>
    </Modal>
  );
}
