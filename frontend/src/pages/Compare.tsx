// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Comparing two runs (docs: design/jobs-and-insights.md, "Comparing runs"): how they were launched differently,
 * the hosts' results, and a grid of tasks by hosts with what changed marked; a cell's output of both runs beside it. */

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  Flex,
  PageSection,
  SearchInput,
  Switch,
  Toolbar,
  ToolbarContent,
  ToolbarItem,
} from "@patternfly/react-core";
import ExchangeAltIcon from "@patternfly/react-icons/dist/esm/icons/exchange-alt-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { api, type Counts, type Job, type JobEvent, type ResultStatus } from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { type Cell, diffLines, durationChanged } from "../compare";
import { Card, Row } from "../components/DetailCard";
import { DetailsPanel } from "../components/DetailsPanel";
import { formatDateTime, formatDuration, formatSeconds } from "../components/format";
import { KindTitle } from "../components/KindTitle";
import { RESULT_LOOK, ResultLabels } from "../components/Results";
import { StatusLabel } from "../components/StatusLabel";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import "./project-detail.css";
import "./compare.css";

interface Comparison {
  differences: { field: string; label: string; a: string | null; b: string | null }[];
  hosts: { host: string; a: Counts | null; b: Counts | null }[];
  tasks: {
    play: string | null;
    task: string | null;
    action: string | null;
    task_path: string | null;
    a: string | null;
    b: string | null;
  }[];
  cells: Cell[];
}

const FRAME = new Set(["playbook_on_start", "playbook_on_play_start", "playbook_on_stats"]);
const same = (x: Counts | null, y: Counts | null) => JSON.stringify(x) === JSON.stringify(y);
/** A task's output lines on a host, without the blank lines around them. */
const outputLines = (events: JobEvent[] | undefined) => {
  const text = (events ?? [])
    .map((e) => e.stdout)
    .filter(Boolean)
    .join("\n")
    .replace(/\r/g, "")
    .replace(/^(\s*\n)+/, "")
    .replace(/(\n\s*)+$/, "");
  return text ? text.split("\n") : [];
};

function Badge({ status }: { status: ResultStatus | null }) {
  if (!status) return <span className="glodrik-muted">–</span>;
  return (
    <span className={`glodrik-badge glodrik-badge-compact glodrik-result-${status}`}>
      {RESULT_LOOK[status].label}
    </span>
  );
}

/** A run in the header's cards. */
function RunCard({ job }: { job: Job | undefined }) {
  if (!job) return <Card title="…" />;
  return (
    <Card title={`Run #${job.number}`}>
      <Row term="Job">
        <Link to={`/jobs/${job.id}`} className="glodrik-name-link">
          {job.template_name} #{job.number}
        </Link>
      </Row>
      <Row term="Status">
        <StatusLabel status={job.status} />
      </Row>
      <Row term="Started">{job.started_at ? formatDateTime(job.started_at) : "–"}</Row>
      <Row term="Duration">
        {job.started_at ? formatDuration(job.started_at, job.finished_at) : "–"}
      </Row>
    </Card>
  );
}

/** One run's output of a task on a host, its lines marked where the other run's differ. */
function Side({
  job,
  events,
  marks,
  uuid,
}: {
  job: Job;
  events: JobEvent[] | undefined;
  marks: Set<number>;
  uuid: string | null;
}) {
  const lines = outputLines(events);
  return (
    <div className="glodrik-compare-side">
      <div className="glodrik-strong">#{job.number}</div>
      {!uuid ? (
        <span className="glodrik-muted">Didn't run on this host</span>
      ) : job.output_deleted_at ? (
        <span className="glodrik-muted">Output deleted after the retention period</span>
      ) : events === undefined ? (
        <span className="glodrik-muted">Loading…</span>
      ) : (
        <pre className="glodrik-compare-output glodrik-mono">
          {lines.map((line, i) => (
            <div key={i} className={marks.has(i) ? "glodrik-compare-marked" : undefined}>
              {line || " "}
            </div>
          ))}
        </pre>
      )}
    </div>
  );
}

function CellDetails({
  a,
  b,
  task,
  host,
  cell,
  onClose,
}: {
  a: Job;
  b: Job;
  task: Comparison["tasks"][number];
  host: string;
  cell: Cell | undefined;
  onClose: () => void;
}) {
  const load = (job: Job, uuid: string | null) => (signal: AbortSignal) =>
    uuid && !job.output_deleted_at
      ? api
          .get<JobEvent[]>(
            `/jobs/${job.id}/events?${new URLSearchParams({ host, task_uuid: uuid })}`,
            signal,
          )
          .then((evs) => evs.filter((e) => !FRAME.has(e.event)))
      : Promise.resolve([]);
  const ea = useLoad(load(a, task.a), [a.id, task.a, host]);
  const eb = useLoad(load(b, task.b), [b.id, task.b, host]);
  const { onlyA, onlyB } = useMemo(
    () => diffLines(outputLines(ea.data), outputLines(eb.data)),
    [ea.data, eb.data],
  );
  const [, , sa, da, sb, db] = cell ?? [0, 0, null, null, null, null];
  return (
    <DetailsPanel title={task.task ?? "Task"} onClose={onClose}>
      <dl className="glodrik-event-facts">
        <Row term="Host">
          <span className="glodrik-mono">{host}</span>
        </Row>
        {task.play && <Row term="Play">{task.play}</Row>}
        {task.task_path && (
          <Row term="Path">
            <span className="glodrik-mono glodrik-break">{task.task_path}</span>
          </Row>
        )}
        <Row term="Result">
          <span className="glodrik-compare-change">
            <Badge status={sa} /> → <Badge status={sb} />
          </span>
        </Row>
        <Row term="Duration">
          {da === null ? "–" : formatSeconds(da)} → {db === null ? "–" : formatSeconds(db)}
        </Row>
      </dl>
      <Side job={a} events={ea.data} marks={onlyA} uuid={task.a} />
      <Side job={b} events={eb.data} marks={onlyB} uuid={task.b} />
    </DetailsPanel>
  );
}

export function ComparePage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const aId = params.get("a") ?? "";
  const bId = params.get("b") ?? "";
  const all = params.get("all") === "1";
  const hostQuery = params.get("host") ?? "";
  const chosen = params.get("cell");
  const set = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes))
      if (v) next.set(k, v);
      else next.delete(k);
    setParams(next, { replace: true });
  };

  const a = useLoad((s) => api.get<Job>(`/jobs/${aId}`, s), [aId]);
  const b = useLoad((s) => api.get<Job>(`/jobs/${bId}`, s), [bId]);
  const cmp = useLoad(
    (s) => api.get<Comparison>(`/jobs/compare?${new URLSearchParams({ a: aId, b: bId })}`, s),
    [aId, bId],
  );
  useBreadcrumb([
    { label: a.data && b.data ? `Compare #${a.data.number} and #${b.data.number}` : "Compare" },
  ]);

  const data = cmp.data;
  const differs = (c: Cell) => c[2] !== c[4] || durationChanged(c[3], c[5]);
  // Hosts and tasks to show: with "Only differences", those with a differing cell (or recap, for hosts).
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  const view = useMemo(() => {
    if (!data) return null;
    const q = hostQuery.trim().toLowerCase();
    const byTask = new Map<number, Map<number, Cell>>();
    for (const c of data.cells) {
      if (!byTask.has(c[0])) byTask.set(c[0], new Map());
      byTask.get(c[0])!.set(c[1], c);
    }
    const hostOk = (i: number) => !q || data.hosts[i].host.toLowerCase().includes(q);
    const differingHosts = new Set(data.cells.filter(differs).map((c) => c[1]));
    data.hosts.forEach((h, i) => {
      if (!same(h.a, h.b)) differingHosts.add(i);
    });
    const hosts = data.hosts
      .map((_, i) => i)
      .filter((i) => hostOk(i) && (all || differingHosts.has(i)));
    const tasks = data.tasks
      .map((_, i) => i)
      .filter((t) => {
        const row = byTask.get(t);
        return all
          ? hosts.some((h) => row?.has(h)) || !row
          : hosts.some((h) => {
              const c = row?.get(h);
              return c && differs(c);
            });
      });
    return { byTask, hosts, tasks, differingHosts };
  }, [data, all, hostQuery]);

  const hostRows = useMemo(
    () => (data && view ? view.hosts.map((i) => data.hosts[i]) : []),
    [data, view],
  );
  const { sorted: sortedHosts, th } = useSort(hostRows, {
    host: (h) => h.host,
    a: (h) => h.a?.failed ?? -1,
    b: (h) => h.b?.failed ?? -1,
  });
  const hostPaging = usePaging(sortedHosts, `${all}|${hostQuery}`);
  const taskPaging = usePaging(view?.tasks ?? [], `${all}|${hostQuery}`);

  const ja = a.data,
    jb = b.data;
  const error = a.error ?? b.error ?? cmp.error;
  const [ct, ch] = chosen ? chosen.split(":").map(Number) : [NaN, NaN];
  const chosenTask = data?.tasks[ct];
  const chosenHost = data?.hosts[ch]?.host;
  const deleted = [ja, jb].filter((j) => j?.output_deleted_at);

  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        <Flex
          justifyContent={{ default: "justifyContentSpaceBetween" }}
          alignItems={{ default: "alignItemsFlexStart" }}
          flexWrap={{ default: "wrap" }}
          gap={{ default: "gapMd" }}
        >
          <div className="glodrik-project-title">
            <KindTitle kind="job">Compare runs</KindTitle>
            <div className="glodrik-muted">
              {ja && jb
                ? `${ja.template_name} #${ja.number} with ${jb.template_name === ja.template_name ? "" : `${jb.template_name} `}#${jb.number}`
                : "…"}
            </div>
          </div>
          <Button
            variant="secondary"
            icon={<ExchangeAltIcon />}
            onClick={() =>
              navigate(`/jobs/compare?${new URLSearchParams({ a: bId, b: aId })}`, {
                replace: true,
              })
            }
          >
            Swap
          </Button>
        </Flex>
      </PageSection>
      <PageSection isFilled>
        {error && <Alert variant="danger" isInline title={error} />}
        <div className="glodrik-compare-body">
          <div className="glodrik-card-grid glodrik-card-grid-even">
            <RunCard job={ja} />
            <RunCard job={jb} />
          </div>
          {data && ja && jb && (
            <Card
              title="Launched differently"
              after={
                data.differences.length > 0 && (
                  <Table aria-label="Launched differently" variant="compact">
                    <Thead>
                      <Tr>
                        <Th>Setting</Th>
                        <Th>#{ja.number}</Th>
                        <Th>#{jb.number}</Th>
                      </Tr>
                    </Thead>
                    <Tbody>
                      {data.differences.map((d) => (
                        <Tr key={d.field}>
                          <Td
                            dataLabel="Setting"
                            className={
                              d.field.startsWith("extra_vars.") ? "glodrik-mono" : undefined
                            }
                          >
                            {d.label}
                          </Td>
                          <Td dataLabel={`#${ja.number}`} className="glodrik-mono glodrik-break">
                            {d.a ?? <span className="glodrik-muted">–</span>}
                          </Td>
                          <Td dataLabel={`#${jb.number}`} className="glodrik-mono glodrik-break">
                            {d.b ?? <span className="glodrik-muted">–</span>}
                          </Td>
                        </Tr>
                      ))}
                    </Tbody>
                  </Table>
                )
              }
            >
              {data.differences.length === 0 ? <Row term="Settings">The same</Row> : undefined}
            </Card>
          )}
          {deleted.length > 0 && (
            <Alert
              variant="info"
              isInline
              title={`The output of ${deleted.map((j) => `#${j!.number}`).join(" and ")} was deleted after the retention period: only the hosts' results compare.`}
            />
          )}
          {data && ja && jb && view && (
            <>
              <Toolbar className="glodrik-compare-toolbar">
                <ToolbarContent>
                  <ToolbarItem>
                    <SearchInput
                      placeholder="Find a host"
                      value={hostQuery}
                      aria-label="Find a host"
                      onChange={(_e, v) => set({ host: v, cell: null })}
                      onClear={() => set({ host: null, cell: null })}
                    />
                  </ToolbarItem>
                  <ToolbarItem alignSelf="center">
                    <Switch
                      id="compare-all"
                      label="Only differences"
                      isChecked={!all}
                      onChange={(_e, on) => set({ all: on ? null : "1", cell: null })}
                    />
                  </ToolbarItem>
                </ToolbarContent>
              </Toolbar>
              <div>
                <Card
                  title="Hosts"
                  after={
                    hostRows.length > 0 && (
                      <Table aria-label="Hosts" variant="compact">
                        <Thead>
                          <Tr>
                            <Th sort={th("host")}>Host</Th>
                            <Th sort={th("a")}>#{ja.number}</Th>
                            <Th sort={th("b")}>#{jb.number}</Th>
                          </Tr>
                        </Thead>
                        <Tbody>
                          {hostPaging.shown.map((h) => (
                            <Tr key={h.host}>
                              <Td dataLabel="Host" className="glodrik-mono">
                                {h.host}
                              </Td>
                              <Td dataLabel={`#${ja.number}`}>
                                {h.a ? (
                                  <ResultLabels counts={h.a} />
                                ) : (
                                  <span className="glodrik-muted">not in this run</span>
                                )}
                              </Td>
                              <Td dataLabel={`#${jb.number}`}>
                                {h.b ? (
                                  <ResultLabels counts={h.b} />
                                ) : (
                                  <span className="glodrik-muted">not in this run</span>
                                )}
                              </Td>
                            </Tr>
                          ))}
                        </Tbody>
                      </Table>
                    )
                  }
                >
                  {hostRows.length === 0 ? (
                    <Row term="Hosts">{all || hostQuery ? "None match" : "The same results"}</Row>
                  ) : undefined}
                </Card>
                {hostRows.length > 0 && <TableFooter {...hostPaging.footer} />}
              </div>
              {data.tasks.length > 0 && (
                <div className={chosenTask && chosenHost ? "glodrik-details-split" : undefined}>
                  <div>
                    <Card
                      title="Tasks"
                      after={
                        view.tasks.length > 0 && view.hosts.length > 0 ? (
                          <div className="glodrik-scroll-x">
                            <Table
                              aria-label="Tasks by host"
                              variant="compact"
                              className="glodrik-compare-grid"
                            >
                              <Thead>
                                <Tr>
                                  <Th>Task</Th>
                                  {view.hosts.map((h) => (
                                    <Th key={h} className="glodrik-mono">
                                      {data.hosts[h].host}
                                    </Th>
                                  ))}
                                </Tr>
                              </Thead>
                              <Tbody>
                                {taskPaging.shown.flatMap((t, i) => {
                                  const task = data.tasks[t];
                                  const prev = i > 0 ? data.tasks[taskPaging.shown[i - 1]] : null;
                                  const rows = [];
                                  if (!prev || prev.play !== task.play) {
                                    rows.push(
                                      <Tr key={`play-${t}`} className="glodrik-compare-play">
                                        <Td colSpan={view.hosts.length + 1}>
                                          <span className="glodrik-muted">Play:</span>{" "}
                                          {task.play || "–"}
                                        </Td>
                                      </Tr>,
                                    );
                                  }
                                  rows.push(
                                    <Tr key={t}>
                                      <Td dataLabel="Task">
                                        <div>{task.task}</div>
                                        {(!task.a || !task.b) && (
                                          <span className="glodrik-tag">
                                            only in #{(task.a ? ja : jb).number}
                                          </span>
                                        )}
                                      </Td>
                                      {view.hosts.map((h) => {
                                        const c = view.byTask.get(t)?.get(h);
                                        if (!c) return <Td key={h} />;
                                        const isChosen = ct === t && ch === h;
                                        const changed = differs(c);
                                        return (
                                          <Td
                                            key={h}
                                            dataLabel={data.hosts[h].host}
                                            className={
                                              isChosen ? "glodrik-compare-chosen" : undefined
                                            }
                                          >
                                            <button
                                              type="button"
                                              className="glodrik-row-button glodrik-compare-cell"
                                              aria-pressed={isChosen}
                                              aria-label={`${task.task ?? "Task"} on ${data.hosts[h].host}`}
                                              onClick={() =>
                                                set({ cell: isChosen ? null : `${t}:${h}` })
                                              }
                                            >
                                              {!c[2] || !c[4] ? (
                                                <Badge status={c[2] ?? c[4]} />
                                              ) : changed ? (
                                                <span className="glodrik-compare-change">
                                                  <Badge status={c[2]} /> → <Badge status={c[4]} />
                                                </span>
                                              ) : (
                                                <span className="glodrik-muted">
                                                  {RESULT_LOOK[c[4]].label}
                                                </span>
                                              )}
                                              {durationChanged(c[3], c[5]) && (
                                                <span className="glodrik-muted glodrik-small">
                                                  {formatSeconds(c[3])} → {formatSeconds(c[5])}
                                                </span>
                                              )}
                                            </button>
                                          </Td>
                                        );
                                      })}
                                    </Tr>,
                                  );
                                  return rows;
                                })}
                              </Tbody>
                            </Table>
                          </div>
                        ) : undefined
                      }
                    >
                      {view.tasks.length === 0 || view.hosts.length === 0 ? (
                        <Row term="Tasks">
                          {all || hostQuery ? "None match" : "The same results"}
                        </Row>
                      ) : undefined}
                    </Card>
                    {view.tasks.length > 0 && view.hosts.length > 0 && (
                      <TableFooter {...taskPaging.footer} />
                    )}
                  </div>
                  {chosenTask && chosenHost && (
                    <CellDetails
                      a={ja}
                      b={jb}
                      task={chosenTask}
                      host={chosenHost}
                      cell={view.byTask.get(ct)?.get(ch)}
                      onClose={() => set({ cell: null })}
                    />
                  )}
                </div>
              )}
              {data.tasks.length === 0 && deleted.length === 0 && (
                <EmptyState titleText="No task results" headingLevel="h2" variant="sm">
                  <EmptyStateBody>Neither run reported a task.</EmptyStateBody>
                </EmptyState>
              )}
            </>
          )}
        </div>
      </PageSection>
    </>
  );
}
