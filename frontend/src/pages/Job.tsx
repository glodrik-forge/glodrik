// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import {
  Alert,
  Button,
  CodeBlock,
  CodeBlockCode,
  Dropdown,
  DropdownGroup,
  DropdownItem,
  DropdownList,
  Flex,
  MenuToggle,
  PageSection,
  SearchInput,
  Switch,
  Tab,
  Tabs,
  TabTitleText,
  ToggleGroup,
  ToggleGroupItem,
  Toolbar,
  ToolbarContent,
  ToolbarItem,
} from "@patternfly/react-core";
import BanIcon from "@patternfly/react-icons/dist/esm/icons/ban-icon";
import ColumnsIcon from "@patternfly/react-icons/dist/esm/icons/columns-icon";
import RedoIcon from "@patternfly/react-icons/dist/esm/icons/redo-icon";
import { LogViewer } from "@patternfly/react-log-viewer";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import {
  lazy,
  type ReactNode,
  Suspense,
  useCallback,
  useContext,
  useEffect,
  useEffectEvent,
  useMemo,
  useState,
} from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  api,
  can,
  FINISHED,
  filterQuery,
  type Inventory,
  type InventoryChanges,
  type Job,
  type JobEvent,
  type JobHost,
  type JobTask,
  type OutputFilter,
  type Project,
  RESULTS,
  type ResultStatus,
  shortCommit,
  type Template,
} from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { CancelJobsModal } from "../components/CancelJobsModal";
import { useRelaunch } from "../components/CredentialSecrets";
import { Card, KindLink, Row, SettingStatus } from "../components/DetailCard";
import { MenuSelect } from "../components/FormCard";
import { formatBytes, formatDuration, formatSeconds, formatTime } from "../components/format";
import { JobProgress } from "../components/JobProgress";
import { KindTitle } from "../components/KindTitle";
import { LiveUpdates } from "../components/LiveUpdates";
import { RESULT_LOOK, ResultLabels, split, sum } from "../components/Results";
import { StatusLabel } from "../components/StatusLabel";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useLatest } from "../components/useLatest";
import { useLiveRefresh } from "../components/useLiveRefresh";
import { useLoad } from "../components/useLoad";
import { VarsView } from "../components/VarsField";
import { runIcon } from "../kindIcons";
import { syncResultText } from "../library";
import { MeContext } from "../me";
import { outputRows, paint } from "../outputLines";
import { streamEvents } from "../sse";
import { SECRET } from "../survey";
import { pathLabel } from "../tree";
import "./project-detail.css";
import "./job.css";
import { ErrorPage } from "../components/ErrorPage";
import { useSort } from "../components/useSort";
import { failedLoad } from "../errorPages";
import { runsFor } from "../launchedBy";
import { failedHosts, hostList } from "../relaunch";
import { optionsText, runOptionsText } from "../runOptions";
import { commitStatusText, webhookLabel } from "../webhooks";

// The chart library is large; only this page needs it, so it loads separately.
const ResultsChart = lazy(() => import("../components/ResultsChart"));

type TabKey = "output" | "hosts" | "tasks";

/** Events arrive in counter order; keep them sorted and without duplicates anyway. */
function addEvents(prev: JobEvent[], more: JobEvent[]): JobEvent[] {
  const seen = new Set(prev.map((e) => e.counter));
  const add = more.filter((e) => !seen.has(e.counter));
  if (!add.length) return prev;
  return [...prev, ...add].sort((a, b) => a.counter - b.counter);
}

/** Filters and tab live in the URL, so links can open a job filtered, e.g. ?host=web1. */
function useJobParams() {
  const [params, setParams] = useSearchParams();
  const filter: OutputFilter = useMemo(
    () => ({
      host: params.get("host") || undefined,
      status: params
        .getAll("status")
        .filter((s): s is ResultStatus => (RESULTS as readonly string[]).includes(s)),
      task: params.get("task") || undefined,
    }),
    [params],
  );
  const tab = (
    ["hosts", "tasks"].includes(params.get("tab") ?? "") ? params.get("tab") : "output"
  ) as TabKey;
  const update = useCallback(
    (change: Partial<OutputFilter> & { tab?: TabKey }) => {
      setParams(
        (old) => {
          const next = new URLSearchParams(old);
          if ("host" in change) change.host ? next.set("host", change.host) : next.delete("host");
          if ("task" in change) change.task ? next.set("task", change.task) : next.delete("task");
          if ("status" in change) {
            next.delete("status");
            for (const s of change.status ?? []) next.append("status", s);
          }
          if ("tab" in change)
            change.tab && change.tab !== "output"
              ? next.set("tab", change.tab)
              : next.delete("tab");
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );
  return { filter, tab, update };
}

function OutputFilters({
  hosts,
  filter,
  update,
  follow,
  onFollow,
}: {
  hosts: JobHost[];
  filter: OutputFilter;
  update: (c: Partial<OutputFilter>) => void;
  follow: boolean;
  onFollow: (on: boolean) => void;
}) {
  const [task, setTask] = useState(filter.task ?? "");
  useEffect(() => setTask(filter.task ?? ""), [filter.task]);
  // The search narrows the output after a short pause, as the jobs list's.
  const latestUpdate = useLatest(update);
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  useEffect(() => {
    if (task === (filter.task ?? "")) return;
    const t = setTimeout(() => latestUpdate.current({ task: task || undefined }), 300);
    return () => clearTimeout(t);
  }, [task]);
  const names = useMemo(() => {
    const n = hosts.map((h) => h.host);
    if (filter.host && !n.includes(filter.host)) n.push(filter.host);
    return n.sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  }, [hosts, filter.host]);
  // Counts for the selected host, or all hosts.
  const counts = split(sum(filter.host ? hosts.filter((h) => h.host === filter.host) : hosts));
  const selected = new Set(filter.status);
  const active = filter.host || filter.task || selected.size;
  return (
    <Toolbar className="glodrik-output-toolbar">
      <ToolbarContent alignItems="center">
        <ToolbarItem className="glodrik-output-host">
          <MenuSelect
            id="output-host"
            ariaLabel="Host"
            value={filter.host ?? ""}
            filter={names.length > 10}
            options={[
              { value: "", label: "All hosts" },
              ...names.map((h) => ({ value: h, label: h })),
            ]}
            onChange={(v) => update({ host: v || undefined })}
          />
        </ToolbarItem>
        <ToolbarItem>
          <ToggleGroup aria-label="Results">
            {RESULTS.map((s) => (
              <ToggleGroupItem
                key={s}
                text={`${RESULT_LOOK[s].label} ${counts[s]}`}
                buttonId={`result-${s}`}
                isSelected={selected.has(s)}
                onChange={(_e, on) =>
                  update({ status: RESULTS.filter((r) => (r === s ? on : selected.has(r))) })
                }
              />
            ))}
          </ToggleGroup>
        </ToolbarItem>
        <ToolbarItem className="glodrik-output-task">
          <SearchInput
            aria-label="Task"
            placeholder="Find a task…"
            value={task}
            onChange={(_e, v) => setTask(v)}
            onClear={() => setTask("")}
          />
        </ToolbarItem>
        {active ? (
          <ToolbarItem>
            <Button
              variant="link"
              onClick={() => update({ host: undefined, status: [], task: undefined })}
            >
              Clear filters
            </Button>
          </ToolbarItem>
        ) : null}
        <ToolbarItem align={{ default: "alignEnd" }}>
          <Switch id="follow" label="Follow" isChecked={follow} onChange={(_e, v) => onFollow(v)} />
        </ToolbarItem>
      </ToolbarContent>
    </Toolbar>
  );
}

/** Live output, restarted whenever the filter changes. Paused (not live), it shows what there was until then. */
export function Output({
  jobId,
  filter,
  finished,
  deleted,
  live = true,
  follow,
  progress,
  onEnd,
}: {
  jobId: string;
  filter: OutputFilter;
  finished: boolean;
  deleted: boolean;
  live?: boolean;
  follow: boolean;
  /** Shown until the output starts. */
  progress?: ReactNode;
  onEnd: () => void;
}) {
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const query = filterQuery(filter);
  const ended = useEffectEvent(onEnd);

  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  useEffect(() => {
    setEvents([]);
    setError(null);
    const ctl = new AbortController();
    streamEvents(
      `/api/jobs/${jobId}/events/stream${query ? `?${query}` : ""}`,
      (m) => {
        if (m.event === "job_event") setEvents((prev) => addEvents(prev, [JSON.parse(m.data)]));
        if (m.event === "end") ended();
      },
      ctl.signal,
    ).catch((e) => setError(e instanceof Error ? e.message : String(e)));
    return () => ctl.abort();
  }, [jobId, query]);

  // The last event to show while paused. The stream goes on, so resuming shows the rest at once.
  const [until, setUntil] = useState<number | null>(null);
  if (live !== (until === null)) setUntil(live ? null : (events.at(-1)?.counter ?? 0));
  const shown = useMemo(
    () => (until === null ? events : events.filter((e) => e.counter <= until)),
    [events, until],
  );

  // A task's error with "\n" in its message: a click on it shows the line breaks, another hides them.
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set());
  const rows = useMemo(() => outputRows(shown, expanded), [shown, expanded]);
  const lines = useMemo(() => rows.map(paint), [rows]);
  const rowAt = (target: EventTarget) => {
    const item = (target as Element).closest?.(".pf-v6-c-log-viewer__list-item");
    const number = Number(item?.querySelector(".pf-v6-c-log-viewer__index")?.textContent);
    return number ? rows[number - 1] : undefined;
  };
  const placeholder = deleted
    ? "(the output was deleted after the retention period; the summaries remain)"
    : finished
      ? query
        ? "(nothing matches these filters)"
        : "(no output)"
      : "Waiting for output…";
  return (
    <>
      {error && <Alert variant="warning" isInline title={`Live output stopped: ${error}`} />}
      {!finished && !query && events.length === 0 && progress}
      {/* biome-ignore lint/a11y/noStaticElementInteractions: a shortcut for the mouse; the text stays readable either way */}
      {/* biome-ignore lint/a11y/useKeyWithClickEvents: as above */}
      <div
        className="glodrik-output"
        onMouseMove={(e) => {
          const key = rowAt(e.target)?.key;
          e.currentTarget.style.cursor = key ? "pointer" : "";
          e.currentTarget.title = key
            ? expanded.has(key)
              ? "Hide line breaks"
              : "Show line breaks"
            : "";
        }}
        onClick={(e) => {
          const key = rowAt(e.target)?.key;
          if (!key || window.getSelection()?.toString()) return;
          setExpanded((prev) => {
            const next = new Set(prev);
            if (!next.delete(key)) next.add(key);
            return next;
          });
        }}
      >
        <LogViewer
          data={lines.length ? lines : [placeholder]}
          hasLineNumbers
          height={600}
          theme="dark"
          isTextWrapped
          useAnsiClasses
          scrollToRow={follow ? lines.length : undefined}
        />
      </div>
    </>
  );
}

/** A link to the job's output filtered (a host's or a task's): the row's name opens it (AGENTS.md, "Links"). */
function OutputLink({
  params,
  children,
}: {
  params: Record<string, string>;
  children: React.ReactNode;
}) {
  return (
    <Link
      to={{ search: new URLSearchParams(params).toString() }}
      replace
      className="glodrik-name-link"
    >
      {children}
    </Link>
  );
}

function HostsTable({ hosts }: { hosts: JobHost[] }) {
  const rows = [...hosts].sort(
    (a, b) =>
      b.failed + b.unreachable - (a.failed + a.unreachable) ||
      a.host.localeCompare(b.host, undefined, { numeric: true }),
  );
  const { sorted, th } = useSort(rows, {
    host: (h) => h.host,
    results: (h) => h.failed + h.unreachable,
    rescued: (h) => h.rescued,
    duration: (h) => h.duration,
  });
  const paging = usePaging(sorted);
  if (!rows.length) return <p className="glodrik-muted">No host results yet.</p>;
  return (
    <>
      <div className="glodrik-panel">
        <Table aria-label="Hosts" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("host")}>Host</Th>
              <Th sort={th("results")}>Results</Th>
              <Th sort={th("rescued")} modifier="fitContent">
                Rescued
              </Th>
              <Th sort={th("duration")} modifier="fitContent">
                Duration
              </Th>
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((h) => (
              <Tr key={h.host}>
                <Td dataLabel="Host">
                  <OutputLink params={{ host: h.host }}>{h.host}</OutputLink>
                </Td>
                <Td dataLabel="Results">
                  <ResultLabels counts={h} />
                </Td>
                <Td dataLabel="Rescued" className="glodrik-number">
                  {h.rescued || ""}
                </Td>
                <Td dataLabel="Duration" className="glodrik-number">
                  {formatSeconds(h.duration)}
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </div>
      <TableFooter {...paging.footer} notes="Hosts with failures first; a host opens its output" />
    </>
  );
}

function TasksTable({ tasks }: { tasks: JobTask[] }) {
  const { sorted, th } = useSort(tasks, {
    task: (t) => t.task,
    module: (t) => t.action,
    where: (t) => t.task_path,
    hosts: (t) => t.hosts,
    results: (t) => t.failed + t.unreachable,
    slowest: (t) => t.duration_max,
    all: (t) => t.duration_total,
  });
  const paging = usePaging(sorted);
  if (!tasks.length) return <p className="glodrik-muted">No task results yet.</p>;
  const slowest = Math.max(...tasks.map((t) => t.duration_max));
  return (
    <>
      <div className="glodrik-panel">
        <Table aria-label="Tasks" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("task")}>Task</Th>
              <Th sort={th("module")}>Module</Th>
              <Th sort={th("where")}>Where</Th>
              <Th sort={th("hosts")} modifier="fitContent">
                Hosts
              </Th>
              <Th sort={th("results")} modifier="wrap">
                Results
              </Th>
              <Th sort={th("slowest")} modifier="wrap">
                Slowest host
              </Th>
              <Th sort={th("all")} modifier="wrap">
                All hosts
              </Th>
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((t, i) => (
              <Tr key={`${t.task_path}-${t.task}-${i}`}>
                <Td dataLabel="Task">
                  {t.task ? (
                    <OutputLink params={{ task: t.task }}>{t.task}</OutputLink>
                  ) : (
                    <span className="glodrik-muted">unnamed</span>
                  )}
                  <div className="glodrik-muted">{t.play}</div>
                </Td>
                <Td dataLabel="Module" className="glodrik-mono">
                  {t.action}
                </Td>
                <Td dataLabel="Where" className="glodrik-mono">
                  {t.task_path}
                </Td>
                <Td dataLabel="Hosts" className="glodrik-number">
                  {t.hosts}
                </Td>
                <Td dataLabel="Results">
                  <ResultLabels counts={t} />
                </Td>
                <Td dataLabel="Slowest host" className="glodrik-number">
                  {formatSeconds(t.duration_max)}
                  {t.duration_max === slowest && tasks.length > 1 ? (
                    <span className="glodrik-muted"> (slowest)</span>
                  ) : null}
                </Td>
                <Td dataLabel="All hosts" className="glodrik-number">
                  {formatSeconds(t.duration_total)}
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </div>
      <TableFooter {...paging.footer} notes="In the order they ran; a task opens its output" />
    </>
  );
}

type Hosts = "all" | "failed";

/** Launch again with the job's own commit, or what a launch runs now: the project's latest synced commit, or
 * (update on launch, a template branch) a fresh sync. On all hosts, or only on those that failed or were
 * unreachable (failed: their names). Without a commit and failed hosts, a plain button. */
function RelaunchMenu({
  job,
  latest,
  syncsFirst,
  failed,
  onRelaunch,
}: {
  job: Job;
  latest: string | null | undefined;
  syncsFirst: string | null;
  failed: string[];
  onRelaunch: (revision: "same" | "latest", hosts: Hosts) => void;
}) {
  const [open, setOpen] = useState(false);
  if (!job.project_revision && !failed.length)
    return (
      <Button icon={<RedoIcon />} onClick={() => onRelaunch("same", "all")}>
        Launch again
      </Button>
    );
  const commits = (hosts: Hosts) =>
    job.project_revision
      ? [
          <DropdownItem
            key={`same-${hosts}`}
            onClick={() => onRelaunch("same", hosts)}
            description={`Commit ${shortCommit(job.project_revision)}, as this job`}
          >
            Same commit
          </DropdownItem>,
          <DropdownItem
            key={`latest-${hosts}`}
            onClick={() => onRelaunch("latest", hosts)}
            description={
              syncsFirst
                ? `Syncs ${syncsFirst} first`
                : latest
                  ? `Commit ${shortCommit(latest)}${latest === job.project_revision ? ", the same" : ""}`
                  : "The project's last sync"
            }
          >
            {syncsFirst ? "Latest commit" : "Latest synced commit"}
          </DropdownItem>,
        ]
      : [
          <DropdownItem
            key={hosts}
            onClick={() => onRelaunch("same", hosts)}
            description={hosts === "failed" ? hostList(failed) : undefined}
          >
            {hosts === "failed" ? "Failed hosts only" : "All hosts"}
          </DropdownItem>,
        ];
  return (
    <Dropdown
      isOpen={open}
      onOpenChange={setOpen}
      popperProps={{ position: "right" }}
      toggle={(ref) => (
        <MenuToggle
          ref={ref}
          variant="primary"
          icon={<RedoIcon />}
          isExpanded={open}
          onClick={() => setOpen((o) => !o)}
        >
          Launch again
        </MenuToggle>
      )}
    >
      {!failed.length ? (
        <DropdownList>{commits("all")}</DropdownList>
      ) : !job.project_revision ? (
        <DropdownList>
          {commits("all")}
          {commits("failed")}
        </DropdownList>
      ) : (
        <>
          <DropdownGroup label="All hosts">
            <DropdownList>{commits("all")}</DropdownList>
          </DropdownGroup>
          <DropdownGroup label={`Failed hosts only: ${hostList(failed)}`}>
            <DropdownList>{commits("failed")}</DropdownList>
          </DropdownGroup>
        </>
      )}
    </Dropdown>
  );
}

/** An external run's (or a test run's, from the glodrik CLI) facts: where it came from, from which commit. */
function ExternalRows({ j, inventory }: { j: Job; inventory?: Inventory | null }) {
  const x = j.external ?? {};
  const testRun = j.trigger === "cli";
  const options = optionsText({ ...x, diff_mode: x.diff });
  return (
    <>
      <Row term="Playbook">
        <span className="glodrik-mono">{j.playbook ?? j.template_name}</span>
      </Row>
      <Row term="Directory">
        {x.cwd ? <span className="glodrik-mono glodrik-break">{x.cwd}</span> : none("–")}
      </Row>
      <Row term="Commit">
        {x.git?.commit ? (
          <>
            <span className="glodrik-mono" title={x.git.commit}>
              {x.git.branch ? `${x.git.branch} · ` : ""}
              {shortCommit(x.git.commit)}
            </span>
            {x.git.dirty && (
              <>
                {" "}
                <span className="glodrik-tag">uncommitted changes</span>
              </>
            )}
            {x.git.remote && (
              <div className="glodrik-muted glodrik-mono glodrik-break">{x.git.remote}</div>
            )}
          </>
        ) : (
          none("not a git repository")
        )}
      </Row>
      <Row term="Inventory">
        {testRun ? (
          inventory ? (
            <KindLink kind="inventory" to={`/inventories/${inventory.id}`}>
              {inventory.name}
            </KindLink>
          ) : j.inventory_id ? (
            none("not visible to you")
          ) : (
            none("–")
          )
        ) : x.inventories?.length ? (
          <span className="glodrik-mono">{x.inventories.join(", ")}</span>
        ) : (
          none("–")
        )}
      </Row>
      {options && <Row term="Options">{options}</Row>}
      {testRun ? (
        <>
          <Row term="Uploaded">
            {x.upload ? `${x.upload.files ?? "?"} files, ${formatBytes(x.upload.size)}` : "–"} from{" "}
            {x.controller ?? "?"}
            <span className="glodrik-muted"> · glodrik CLI {x.cli_version ?? ""}</span>
            {x.upload && (
              <div className="glodrik-muted glodrik-mono" title="SHA-256 of the upload">
                {x.upload.sha256.slice(0, 16)}…
              </div>
            )}
          </Row>
          {x.install_requirements != null && (
            <Row term="Install requirements">
              <SettingStatus enabled={x.install_requirements} />
            </Row>
          )}
          {x.roles_path && (
            <Row term="Roles path">
              <span className="glodrik-mono">{x.roles_path.join(", ")}</span>
            </Row>
          )}
          {x.collections_path && (
            <Row term="Collections path">
              <span className="glodrik-mono">{x.collections_path.join(", ")}</span>
            </Row>
          )}
        </>
      ) : (
        <Row term="Reported by">
          glodrik.report {x.plugin_version ?? ""} · ansible-core {x.ansible_version ?? "?"}
          {x.token && <span className="glodrik-muted"> · token {x.token}</span>}
        </Row>
      )}
    </>
  );
}

const none = (text: string) => <span className="glodrik-muted">{text}</span>;

/** "2 hosts added, 1 changed · 1 group removed": an inventory sync's changes. */
function changesText(c: InventoryChanges): string {
  const part = (noun: string, added: number, changed: number, removed: number) => {
    const bits = [
      added && `${added} added`,
      changed && `${changed} changed`,
      removed && `${removed} removed`,
    ].filter(Boolean) as string[];
    return bits.length ? `${noun}: ${bits.join(", ")}` : null;
  };
  return (
    [
      part("Hosts", c.hosts_added, c.hosts_changed, c.hosts_removed),
      part("Groups", c.groups_added, c.groups_changed, c.groups_removed),
    ]
      .filter(Boolean)
      .join(" · ") || "No changes"
  );
}

export function JobPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { filter, tab, update } = useJobParams();
  const job = useLoad((s) => api.get<Job>(`/jobs/${id}`, s), [id]);
  const hosts = useLoad((s) => api.get<JobHost[]>(`/jobs/${id}/hosts`, s), [id]);
  const tasks = useLoad((s) => api.get<JobTask[]>(`/jobs/${id}/tasks`, s), [id]);
  const templateId = job.data?.template_id;
  const template = useLoad(
    (s) =>
      templateId
        ? api.get<Template>(`/templates/${templateId}`, s).catch(() => null)
        : Promise.resolve(undefined),
    [templateId],
  );
  const [now, setNow] = useState(Date.now());
  const [follow, setFollow] = useState(true);
  const finished = job.data ? FINISHED.includes(job.data.status) : false;
  const summarized = Boolean(job.data?.summarized_at);

  // While the job runs, and until it's summarized: status, duration, host and task results. Paused per job: a
  // relaunch, which opens here too, starts live.
  const updating = Boolean(job.data) && !summarized;
  const [paused, setPaused] = useState<string | null>(null);
  const live = paused !== id;
  const interval = finished ? 2000 : 3000;
  const { reload: reloadJob } = job;
  const { reload: reloadHosts } = hosts;
  const { reload: reloadTasks } = tasks;
  const refresh = useCallback(() => {
    reloadJob();
    reloadHosts();
    reloadTasks();
  }, [reloadJob, reloadHosts, reloadTasks]);
  const refreshNow = () => {
    refresh();
    setNow(Date.now());
  };
  useLiveRefresh(updating && live, interval, refreshNow);

  const projectId = job.data?.project_id;
  const project = useLoad(
    (s) =>
      projectId
        ? api.get<Project>(`/projects/${projectId}`, s).catch(() => null)
        : Promise.resolve(undefined),
    [projectId],
  );
  const inventoryId = job.data?.inventory_id;
  const inventory = useLoad(
    (s) =>
      inventoryId
        ? api.get<Inventory>(`/inventories/${inventoryId}`, s).catch(() => null)
        : Promise.resolve(undefined),
    [inventoryId],
  );
  // The inventory syncs a launch waits for; one the user can't see is named without a link.
  const syncIds = job.data?.inventory_sync_ids.join(",") ?? "";
  const inventorySyncs = useLoad(
    (s) =>
      Promise.all(
        (syncIds ? syncIds.split(",") : []).map((sid) =>
          api.get<Job>(`/jobs/${sid}`, s).catch(() => sid),
        ),
      ),
    [syncIds],
  );
  // The template's run before this one, finished, to compare with (Compare.tsx).
  const previous = useLoad(
    (s) =>
      finished && job.data?.kind === "playbook" && templateId
        ? api.get<{ id: string; number: number } | null>(`/jobs/${id}/previous`, s)
        : Promise.resolve(null),
    [id, finished, templateId],
  );
  const [relaunchError, setRelaunchError] = useState<string | null>(null);
  const [canceling, setCanceling] = useState(false);
  const me = useContext(MeContext);

  const relauncher = useRelaunch((next) => navigate(`/jobs/${next.id}`), setRelaunchError);
  /** Same limit and extra variables; a git job with its own commit (same) or the latest synced one. */
  async function relaunch(revision: "same" | "latest" = "same", hosts: Hosts = "all") {
    setRelaunchError(null);
    if (job.data) await relauncher.relaunch(job.data, { revision, hosts });
  }

  const j = job.data;
  useBreadcrumb([{ label: j ? `${j.template_name} #${j.number}` : "…" }]);
  const hostRows = hosts.data ?? [];
  const taskRows = tasks.data ?? [];
  const sync =
    j?.kind === "project_sync" || j?.kind === "inventory_sync" || j?.kind === "library_sync";
  const external = j?.kind === "external" || j?.trigger === "cli";
  const t = template.data ?? undefined;
  const p = project.data ?? undefined;
  const inv = inventory.data ?? undefined;
  // Where it came from, in the header as the template page's "Folder:": a plain link, or why there's none.
  const headLink = (to: string | null, label: string) =>
    to ? (
      <Link to={to} className="glodrik-folder-link glodrik-inline">
        {label}
      </Link>
    ) : (
      <span>{label}</span>
    );
  const origin = !j ? null : j.kind === "project_sync" ? (
    <>
      Project:{" "}
      {p
        ? headLink(`/projects/${p.id}`, p.name)
        : headLink(null, `${j.template_name}${j.project_id ? "" : " (deleted)"}`)}
    </>
  ) : j.kind === "inventory_sync" ? (
    <>
      Inventory:{" "}
      {inv ? headLink(`/inventories/${inv.id}`, inv.name) : headLink(null, j.template_name)}
      {!j.inventory_source_id && " (source deleted)"}
    </>
  ) : j.kind === "library_import" ? (
    <>
      Namespace:{" "}
      {headLink(
        j.library_namespace_id ? `/library/namespaces/${j.library_namespace_id}` : null,
        j.template_name.split(".")[0],
      )}
    </>
  ) : j.kind === "library_sync" ? (
    <>
      Remote source:{" "}
      {headLink(
        j.library_remote_source_id ? `/library/remote-sources/${j.library_remote_source_id}` : null,
        `${j.template_name}${j.library_remote_source_id ? "" : " (deleted)"}`,
      )}
    </>
  ) : (
    <>
      Template:{" "}
      {t
        ? headLink(`/templates/${t.id}`, pathLabel([...t.folder_path, t.name]))
        : headLink(
            null,
            `${j.template_name} (${j.template_id ? "not visible to you" : "deleted"})`,
          )}
    </>
  );
  // What it ran with, in the cards: the kind's icon and the name (KindLink), as on the template's Job card.
  const projectLink = p ? (
    <KindLink kind="project" to={`/projects/${p.id}`}>
      {p.name}
    </KindLink>
  ) : project.data === null ? (
    none("not visible to you")
  ) : j?.project_id ? (
    "…"
  ) : (
    none("–")
  );
  const inventoryLink = inv ? (
    <KindLink kind="inventory" to={`/inventories/${inv.id}`}>
      {inv.name}
    </KindLink>
  ) : inventory.data === null ? (
    none("not visible to you")
  ) : j?.inventory_id ? (
    "…"
  ) : (
    none("–")
  );
  const mayCancel =
    j &&
    !finished &&
    (j.trigger === "cli"
      ? me?.username === j.launched_by || me?.is_admin
      : j.kind === "project_sync"
        ? can(p, "use")
        : j.kind === "inventory_sync"
          ? can(inv, "use")
          : j.kind === "library_import" || j.kind === "library_sync"
            ? true
            : can(t, "run"));
  const timeoutRow = j && (
    <Row term="Timeout">
      {j.timeout_seconds ? formatSeconds(j.timeout_seconds) : none("no limit")}
    </Row>
  );

  // What it ran from the project: branch, commit (and the content commit), submodules.
  const commitRows = j && (
    <>
      {j.project_branch && (
        <Row term="Branch">
          <span className="glodrik-mono">{j.project_branch}</span>
        </Row>
      )}
      {j.project_revision && (
        <Row term="Commit">
          <span>
            <span className="glodrik-mono" title={j.project_revision}>
              {shortCommit(j.project_revision)}
            </span>
            {j.project_content_revision && (
              <span className="glodrik-muted" title={j.project_content_revision}>
                {" "}
                + collections and roles (
                <span className="glodrik-mono">{shortCommit(j.project_content_revision)}</span>)
              </span>
            )}
          </span>
        </Row>
      )}
      {j.project_submodules.length > 0 && (
        <Row term="Submodules">
          {j.project_submodules.map((sm) => (
            <div key={sm.path} className="glodrik-mono">
              {sm.path} <span title={sm.commit}>{shortCommit(sm.commit)}</span>
            </div>
          ))}
        </Row>
      )}
    </>
  );
  const eeRow = j && (j.ee_image || j.ee_digest) && (
    <Row term="Execution environment">
      {j.ee_image &&
        (j.execution_environment_id ? (
          <KindLink
            kind="execution_environment"
            to={`/environments/${j.execution_environment_id}`}
            className="glodrik-mono glodrik-break"
          >
            {j.ee_image}
          </KindLink>
        ) : (
          <span className="glodrik-mono glodrik-break">{j.ee_image}</span>
        ))}
      {j.ee_digest && (
        <div className="glodrik-muted glodrik-mono glodrik-ellipsis" title={j.ee_digest}>
          {j.ee_digest}
        </div>
      )}
    </Row>
  );

  const failed = failedLoad(job);
  if (failed) return <ErrorPage {...failed} />;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {j && (
          <Flex
            justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }}
            gap={{ default: "gapMd" }}
          >
            <div className="glodrik-project-title">
              <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }}>
                <KindTitle kind="job" icon={runIcon(j)}>
                  {j.template_name}
                  <span className="glodrik-muted"> #{j.number}</span>
                </KindTitle>
                <StatusLabel
                  status={j.status}
                  label={j.status === "running" && j.cancel_requested_at ? "canceling" : undefined}
                />
                {j.external && <span className="glodrik-tag">External</span>}
                {j.trigger === "cli" && <span className="glodrik-tag">Test run</span>}
              </Flex>
              {!external && <div className="glodrik-muted glodrik-project-path">{origin}</div>}
            </div>
            <Flex gap={{ default: "gapSm" }} justifyContent={{ default: "justifyContentFlexEnd" }}>
              {updating && (
                <LiveUpdates
                  active={live}
                  interval={interval}
                  onToggle={() => {
                    setPaused(live ? id : null);
                    if (!live) refreshNow();
                  }}
                />
              )}
              {mayCancel && (
                <Button
                  variant="secondary"
                  isDanger
                  icon={<BanIcon />}
                  isDisabled={Boolean(j.cancel_requested_at)}
                  onClick={() => setCanceling(true)}
                >
                  {j.cancel_requested_at ? "Canceling…" : "Cancel"}
                </Button>
              )}
              {previous.data && (
                <Button
                  variant="secondary"
                  icon={<ColumnsIcon />}
                  onClick={() =>
                    navigate(
                      `/jobs/compare?${new URLSearchParams({ a: previous.data!.id, b: j.id })}`,
                    )
                  }
                >
                  Compare with #{previous.data.number}
                </Button>
              )}
              {((j.kind === "project_sync" && can(p, "use")) ||
                (j.kind === "library_sync" && j.library_remote_source_id) ||
                (j.kind === "inventory_sync" && j.inventory_source_id && can(inv, "use"))) && (
                <Button icon={<RedoIcon />} onClick={() => void relaunch()}>
                  Sync again
                </Button>
              )}
              {j.kind === "playbook" && j.template_id && can(t, "run") && (
                <RelaunchMenu
                  job={j}
                  latest={t?.project_id === j.project_id ? p?.revision : undefined}
                  syncsFirst={
                    t?.branch
                      ? `branch ${t.branch}`
                      : p?.update_on_launch && t?.project_id === j.project_id
                        ? "the project"
                        : null
                  }
                  failed={FINISHED.includes(j.status) ? failedHosts(hostRows) : []}
                  onRelaunch={(r, h) => void relaunch(r, h)}
                />
              )}
            </Flex>
          </Flex>
        )}
      </PageSection>
      <PageSection>
        <div className="glodrik-project-details">
          {(job.error || relaunchError) && (
            <Alert variant="danger" isInline title={job.error ?? relaunchError} />
          )}
          {j && j.warnings.length > 0 && (
            <Alert
              variant="warning"
              isInline
              title={j.warnings.length === 1 ? "Warning" : `${j.warnings.length} warnings`}
            >
              {j.warnings.map((w) => (
                <div key={w}>{w}</div>
              ))}
            </Alert>
          )}
          {j?.status === "pending" && j.pending_reason && (
            <Alert variant="info" isInline title="Waiting for a worker">
              {j.pending_reason}
              {j.no_worker_since && (
                <>
                  {" "}
                  · since {formatTime(j.no_worker_since)}. It ends with an error if no worker can
                  take it in time.
                </>
              )}
            </Alert>
          )}
          {j?.status === "running" && j.cancel_requested_at && (
            <Alert
              variant="info"
              isInline
              title={`Cancel requested by ${j.canceled_by ?? "someone"}`}
            >
              The worker is stopping the job.
            </Alert>
          )}
          {j?.status === "canceled" && (
            <Alert
              variant="info"
              isInline
              title={j.canceled_by ? `Canceled by ${j.canceled_by}` : "Canceled"}
            >
              {j.error}
            </Alert>
          )}
          {j?.error && j.status !== "canceled" && (
            <Alert
              variant="danger"
              isInline
              title={
                j.status === "failed"
                  ? sync
                    ? "Why the sync failed"
                    : j.kind === "library_import"
                      ? "Why the import failed"
                      : "Why it failed"
                  : j.kind === "external"
                    ? "The run ended without its result"
                    : "The job couldn't run"
              }
            >
              <CodeBlock>
                <CodeBlockCode>{j.error}</CodeBlockCode>
              </CodeBlock>
            </Alert>
          )}
          {j && (
            <div className="glodrik-card-grid">
              {external ? (
                <Card title={j.trigger === "cli" ? "Test run" : "External run"}>
                  <ExternalRows j={j} inventory={inventory.data} />
                  <Row term="Limit">
                    {j.limit ? <span className="glodrik-mono">{j.limit}</span> : none("all hosts")}
                  </Row>
                </Card>
              ) : j.kind === "project_sync" ? (
                <Card title="Sync">
                  {commitRows}
                  {eeRow}
                  {timeoutRow}
                </Card>
              ) : j.kind === "library_import" ? (
                <Card title="Import">
                  <Row term="Version">
                    <span className="glodrik-mono">{j.template_name}</span>
                  </Row>
                  {eeRow}
                  {timeoutRow}
                </Card>
              ) : j.kind === "library_sync" ? (
                <Card title="Sync">
                  <Row term="Versions">
                    {j.library_result ? syncResultText(j.library_result) : none("–")}
                  </Row>
                  {j.library_result && j.library_result.collections.length > 0 && (
                    <Row term="Collections">
                      <span className="glodrik-mono glodrik-break">
                        {j.library_result.collections.join(", ")}
                      </span>
                    </Row>
                  )}
                  {eeRow}
                  {timeoutRow}
                </Card>
              ) : j.kind === "inventory_sync" ? (
                <Card title="Sync">
                  <Row term="Changes">
                    {j.inventory_changes ? changesText(j.inventory_changes) : none("–")}
                  </Row>
                  {eeRow}
                  {timeoutRow}
                </Card>
              ) : (
                // The template's Job card, in its order, with what this job ran.
                <Card title="Job">
                  <Row term="Project">{projectLink}</Row>
                  <Row term="Playbook">
                    {j.playbook ? <span className="glodrik-mono">{j.playbook}</span> : none("–")}
                  </Row>
                  {commitRows}
                  <Row term="Inventory">{inventoryLink}</Row>
                  <Row term="Limit">
                    {j.limit ? (
                      <span className="glodrik-mono">{j.limit}</span>
                    ) : (
                      none("all hosts of the inventory")
                    )}
                  </Row>
                  {j.strict_scope != null && (
                    <Row term="Strict scope">
                      <SettingStatus enabled={j.strict_scope} />
                    </Row>
                  )}
                  <Row term={j.strict_scope === false ? "Planned hosts" : "Hosts in scope"}>
                    {j.scope.length ? (
                      <span className="glodrik-tags">
                        {j.scope.map((h) => (
                          <span key={h} className="glodrik-tag glodrik-mono">
                            {h}
                          </span>
                        ))}
                      </span>
                    ) : (
                      none("–")
                    )}
                  </Row>
                  {eeRow}
                  {timeoutRow}
                  <Row term="Options">{runOptionsText(j) || none("none: Ansible's defaults")}</Row>
                </Card>
              )}
              <div className="glodrik-card-column">
                <Card title="Run">
                  <Row term="Created">{formatTime(j.created_at)}</Row>
                  <Row term="Duration">
                    {formatDuration(j.started_at, j.finished_at, now) || none("not started")}
                  </Row>
                  <Row term={j.kind === "external" ? "Run by" : "Launched by"}>
                    {j.trigger === "schedule" ? (
                      <span>
                        Schedule{" "}
                        {j.schedule_id ? (
                          <Link to={`/schedules/${j.schedule_id}/edit`}>{j.schedule_name}</Link>
                        ) : (
                          <>
                            {j.schedule_name} {none("(deleted)")}
                          </>
                        )}
                        {none(runsFor(j))}
                      </span>
                    ) : j.webhook_info ? (
                      <span>
                        {webhookLabel(j.webhook_info)}
                        {none(runsFor(j))}
                      </span>
                    ) : j.trigger === "host_request" && j.host_request ? (
                      <span>
                        Host request from{" "}
                        <span className="glodrik-mono">{j.host_request.host}</span>
                        {none(runsFor(j))}
                      </span>
                    ) : (
                      (j.launched_by ?? none("unknown"))
                    )}
                  </Row>
                  {j.host_request?.address && (
                    <Row term="Connected to">
                      <span className="glodrik-mono">{j.host_request.address}</span>
                      {none(`, as ${j.host_request.host} reported`)}
                    </Row>
                  )}
                  {j.webhook_info && j.webhook_info.source !== "generic" && (
                    <Row term="Result to git server">
                      {(({ text, muted }) => (muted ? none(text) : text))(
                        commitStatusText(j.webhook_info, j.commit_status ?? null),
                      )}
                    </Row>
                  )}
                  {(j.sync_job_id || j.inventory_sync_ids.length > 0) && (
                    <Row term={j.status === "waiting" ? "Waiting for" : "Synced first"}>
                      {j.sync_job_id && <Link to={`/jobs/${j.sync_job_id}`}>The project</Link>}
                      {(inventorySyncs.data ?? []).map((sj, i) => (
                        <span key={typeof sj === "string" ? sj : sj.id}>
                          {(i > 0 || j.sync_job_id) && " · "}
                          {typeof sj === "string" ? (
                            "An inventory source"
                          ) : (
                            <Link to={`/jobs/${sj.id}`}>{sj.template_name}</Link>
                          )}
                        </span>
                      ))}
                    </Row>
                  )}
                  {j.kind !== "external" && (
                    <Row term="Worker">
                      {j.worker ??
                        (j.assigned_worker ? `assigned to ${j.assigned_worker}` : none("–"))}
                    </Row>
                  )}
                  <Row term="Return code">{j.rc ?? none("–")}</Row>
                </Card>
                {hostRows.length > 0 && (
                  <Card
                    title="Results"
                    after={
                      <Suspense fallback={null}>
                        <ResultsChart
                          hosts={hostRows}
                          onSelect={(st) => update({ status: [st], tab: "output" })}
                        />
                      </Suspense>
                    }
                  />
                )}
                {j.kind === "playbook" && (
                  <Card
                    title="Extra variables"
                    after={
                      <>
                        {Object.keys(j.extra_vars).length || j.secret_var_names.length ? (
                          <VarsView
                            vars={{
                              ...j.extra_vars,
                              ...Object.fromEntries(j.secret_var_names.map((n) => [n, SECRET])),
                            }}
                          />
                        ) : (
                          none("None")
                        )}
                        {j.secret_var_names.length > 0 && (
                          <div className="glodrik-muted">
                            {j.secret_var_names.join(", ")}: secret survey answer
                            {j.secret_var_names.length === 1 ? "" : "s"}, masked in the output
                          </div>
                        )}
                      </>
                    }
                  />
                )}
              </div>
            </div>
          )}
        </div>
        {canceling && j && (
          <CancelJobsModal jobs={[j]} onClose={() => setCanceling(false)} onDone={refresh} />
        )}
        {relauncher.dialog}
      </PageSection>
      <PageSection isFilled>
        <Tabs
          activeKey={tab}
          onSelect={(_e, k) => update({ tab: k as TabKey })}
          aria-label="Job details"
          mountOnEnter
        >
          <Tab eventKey="output" title={<TabTitleText>Output</TabTitleText>}>
            <OutputFilters
              hosts={hostRows}
              filter={filter}
              update={update}
              follow={follow}
              onFollow={setFollow}
            />
            {j && (
              <Output
                jobId={id}
                filter={filter}
                finished={finished}
                deleted={Boolean(j.output_deleted_at)}
                live={live || !updating}
                follow={follow}
                progress={<JobProgress job={j} live={live} now={now} />}
                onEnd={() => {
                  if (live) refresh();
                }}
              />
            )}
          </Tab>
          <Tab
            eventKey="hosts"
            title={
              <TabTitleText>
                Hosts <span className="glodrik-count-chip">{hostRows.length}</span>
              </TabTitleText>
            }
          >
            <HostsTable hosts={hostRows} />
          </Tab>
          <Tab
            eventKey="tasks"
            title={
              <TabTitleText>
                Tasks <span className="glodrik-count-chip">{taskRows.length}</span>
              </TabTitleText>
            }
          >
            <TasksTable tasks={taskRows} />
          </Tab>
        </Tabs>
      </PageSection>
    </>
  );
}
