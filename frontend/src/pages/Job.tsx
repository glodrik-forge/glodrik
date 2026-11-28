import { lazy, Suspense, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { MeContext } from "../me";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  Alert, Button, Card, CardBody, CodeBlock, CodeBlockCode, DescriptionList, DescriptionListDescription,
  DescriptionListGroup, DescriptionListTerm, Dropdown, DropdownItem, DropdownList, Flex, FlexItem, FormSelect, Label,
  FormSelectOption, MenuToggle, PageSection, SearchInput,
  Switch, Tab, Tabs, TabTitleText, ToggleGroup, ToggleGroupItem, Toolbar, ToolbarContent, ToolbarItem,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { LogViewer } from "@patternfly/react-log-viewer";
import BanIcon from "@patternfly/react-icons/dist/esm/icons/ban-icon";
import RedoIcon from "@patternfly/react-icons/dist/esm/icons/redo-icon";
import SyncAltIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import {
  can,
  api, FINISHED, filterQuery, getToken, RESULTS, type Job, type JobEvent, type JobHost, type JobTask,
  type OutputFilter, type Project, type ResultStatus, type Template, shortCommit, type Inventory, type InventoryChanges,
} from "../api";
import { TableFooter, usePaging } from "../components/TableFooter";
import { ResultLabels, RESULT_LOOK, split, sum } from "../components/Results";
import { StatusLabel } from "../components/StatusLabel";
import { ConfirmModal } from "../components/ConfirmModal";
import { KIND_ICONS, toneClass } from "../kindIcons";
import { VarsView } from "../components/VarsField";
import { SECRET } from "../survey";
import { formatBytes, formatDuration, formatSeconds, formatTime } from "../components/format";
import { useLoad } from "../components/useLoad";
import { streamEvents } from "../sse";
import { pathLabel } from "../tree";
import { useBreadcrumb } from "../breadcrumb";
import { KindTitle } from "../components/KindTitle";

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
  const filter: OutputFilter = useMemo(() => ({
    host: params.get("host") || undefined,
    status: params.getAll("status").filter((s): s is ResultStatus => (RESULTS as readonly string[]).includes(s)),
    task: params.get("task") || undefined,
  }), [params]);
  const tab = (["hosts", "tasks"].includes(params.get("tab") ?? "") ? params.get("tab") : "output") as TabKey;
  const update = useCallback((change: Partial<OutputFilter> & { tab?: TabKey }) => {
    setParams((old) => {
      const next = new URLSearchParams(old);
      if ("host" in change) change.host ? next.set("host", change.host) : next.delete("host");
      if ("task" in change) change.task ? next.set("task", change.task) : next.delete("task");
      if ("status" in change) {
        next.delete("status");
        for (const s of change.status ?? []) next.append("status", s);
      }
      if ("tab" in change) change.tab && change.tab !== "output" ? next.set("tab", change.tab) : next.delete("tab");
      return next;
    }, { replace: true });
  }, [setParams]);
  return { filter, tab, update };
}

function OutputFilters({ hosts, filter, update }: {
  hosts: JobHost[]; filter: OutputFilter; update: (c: Partial<OutputFilter>) => void;
}) {
  const [task, setTask] = useState(filter.task ?? "");
  useEffect(() => setTask(filter.task ?? ""), [filter.task]);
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
    <Toolbar>
      <ToolbarContent>
        <ToolbarItem>
          <FormSelect aria-label="Host" value={filter.host ?? ""} onChange={(_e, v) => update({ host: v || undefined })}
            style={{ minWidth: "12rem" }}>
            <FormSelectOption value="" label="All hosts" />
            {names.map((h) => <FormSelectOption key={h} value={h} label={h} />)}
          </FormSelect>
        </ToolbarItem>
        <ToolbarItem>
          <ToggleGroup aria-label="Results" isCompact>
            {RESULTS.map((s) => (
              <ToggleGroupItem key={s} text={`${RESULT_LOOK[s].label} ${counts[s]}`} buttonId={`result-${s}`}
                isSelected={selected.has(s)}
                onChange={(_e, on) => update({ status: RESULTS.filter((r) => (r === s ? on : selected.has(r))) })} />
            ))}
          </ToggleGroup>
        </ToolbarItem>
        <ToolbarItem>
          <SearchInput aria-label="Task" placeholder="Task name" value={task} onChange={(_e, v) => setTask(v)}
            onSearch={(_e, v) => update({ task: v || undefined })}
            onClear={() => { setTask(""); update({ task: undefined }); }} />
        </ToolbarItem>
        {active ? (
          <ToolbarItem>
            <Button variant="link" onClick={() => update({ host: undefined, status: [], task: undefined })}>
              Clear filters
            </Button>
          </ToolbarItem>
        ) : null}
      </ToolbarContent>
    </Toolbar>
  );
}

/** Live output, restarted whenever the filter changes. */
function Output({ jobId, filter, finished, deleted, onEnd }: {
  jobId: string; filter: OutputFilter; finished: boolean; deleted: boolean; onEnd: () => void;
}) {
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [follow, setFollow] = useState(true);
  const query = filterQuery(filter);

  useEffect(() => {
    setEvents([]);
    setError(null);
    const ctl = new AbortController();
    streamEvents(`/api/jobs/${jobId}/events/stream${query ? `?${query}` : ""}`, getToken() ?? "", (m) => {
      if (m.event === "job_event") setEvents((prev) => addEvents(prev, [JSON.parse(m.data)]));
      if (m.event === "end") onEnd();
    }, ctl.signal).catch((e) => setError(e instanceof Error ? e.message : String(e)));
    return () => ctl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId, query]);

  const lines = useMemo(() => events.flatMap((e) => (e.stdout ? e.stdout.split(/\r?\n/) : [])), [events]);
  const placeholder = deleted ? "(the output was deleted after the retention period; the summaries remain)"
    : finished ? (query ? "(nothing matches these filters)" : "(no output)") : "Waiting for output…";
  return (
    <>
        <Flex justifyContent={{ default: "justifyContentFlexEnd" }}>
          <Switch id="follow" label="Follow" isChecked={follow} onChange={(_e, v) => setFollow(v)} />
        </Flex>
        {error && <Alert variant="warning" isInline title={`Live output stopped: ${error}`} />}
        <LogViewer data={lines.length ? lines : [placeholder]} hasLineNumbers height={600} theme="dark" isTextWrapped
          scrollToRow={follow ? lines.length : undefined} />
    </>
  );
}

function HostsTable({ hosts, onShow }: { hosts: JobHost[]; onShow: (host: string) => void }) {
  const rows = [...hosts].sort((a, b) => (b.failed + b.unreachable) - (a.failed + a.unreachable)
    || a.host.localeCompare(b.host, undefined, { numeric: true }));
  const paging = usePaging(rows);
  if (!rows.length) return <p className="glodrik-muted">No host results yet.</p>;
  return (
    <>
      <div className="glodrik-panel">
        <Table aria-label="Hosts" variant="compact">
          <Thead>
            <Tr><Th>Host</Th><Th>Results</Th><Th modifier="fitContent">Rescued</Th><Th modifier="fitContent">Duration</Th>
              <Th screenReaderText="Output" /></Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((h) => (
              <Tr key={h.host}>
                <Td dataLabel="Host">{h.host}</Td>
                <Td dataLabel="Results"><ResultLabels counts={h} /></Td>
                <Td dataLabel="Rescued" className="glodrik-number">{h.rescued || ""}</Td>
                <Td dataLabel="Duration" className="glodrik-number">{formatSeconds(h.duration)}</Td>
                <Td isActionCell modifier="nowrap">
                  <Button variant="link" isInline onClick={() => onShow(h.host)}>Show output</Button>
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </div>
      <TableFooter {...paging.footer} notes="Hosts with failures first" />
    </>
  );
}

function TasksTable({ tasks, onShow }: { tasks: JobTask[]; onShow: (task: string) => void }) {
  const paging = usePaging(tasks);
  if (!tasks.length) return <p className="glodrik-muted">No task results yet.</p>;
  const slowest = Math.max(...tasks.map((t) => t.duration_max));
  return (
    <>
      <div className="glodrik-panel">
        <Table aria-label="Tasks" variant="compact">
          <Thead>
            <Tr><Th>Task</Th><Th>Module</Th><Th>Where</Th><Th modifier="fitContent">Hosts</Th><Th modifier="wrap">Results</Th>
              <Th modifier="wrap">Slowest host</Th><Th modifier="wrap">All hosts</Th><Th screenReaderText="Output" /></Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((t, i) => (
              <Tr key={`${t.task_path}-${t.task}-${i}`}>
                <Td dataLabel="Task">{t.task}<div className="glodrik-muted">{t.play}</div></Td>
                <Td dataLabel="Module" className="glodrik-mono">{t.action}</Td>
                <Td dataLabel="Where" className="glodrik-mono">{t.task_path}</Td>
                <Td dataLabel="Hosts" className="glodrik-number">{t.hosts}</Td>
                <Td dataLabel="Results"><ResultLabels counts={t} /></Td>
                <Td dataLabel="Slowest host" className="glodrik-number">
                  {formatSeconds(t.duration_max)}
                  {t.duration_max === slowest && tasks.length > 1 ? <span className="glodrik-muted"> (slowest)</span> : null}
                </Td>
                <Td dataLabel="All hosts" className="glodrik-number">{formatSeconds(t.duration_total)}</Td>
                <Td isActionCell modifier="nowrap">
                  {t.task && <Button variant="link" isInline onClick={() => onShow(t.task!)}>Show output</Button>}
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </div>
      <TableFooter {...paging.footer} notes="In the order they ran" />
    </>
  );
}

/** Launch again with the job's own commit, or what a launch runs now: the project's latest synced commit, or
 * (update on launch, a template branch) a fresh sync. */
function RelaunchMenu({ job, latest, syncsFirst, onRelaunch }: {
  job: Job; latest: string | null | undefined; syncsFirst: string | null;
  onRelaunch: (revision: "same" | "latest") => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Dropdown isOpen={open} onOpenChange={setOpen} popperProps={{ position: "right" }}
      toggle={(ref) => (
        <MenuToggle ref={ref} variant="secondary" icon={<RedoIcon />} isExpanded={open} onClick={() => setOpen((o) => !o)}>
          Launch again
        </MenuToggle>
      )}>
      <DropdownList>
        <DropdownItem key="same" onClick={() => onRelaunch("same")}
          description={`Commit ${shortCommit(job.project_revision)}, as this job`}>
          Same commit
        </DropdownItem>
        <DropdownItem key="latest" onClick={() => onRelaunch("latest")}
          description={syncsFirst ? `Syncs ${syncsFirst} first`
            : latest ? `Commit ${shortCommit(latest)}${latest === job.project_revision ? ", the same" : ""}`
            : "The project's last sync"}>
          {syncsFirst ? "Latest commit" : "Latest synced commit"}
        </DropdownItem>
      </DropdownList>
    </Dropdown>
  );
}

/** An external run's facts: where it ran, from which commit, how (docs: design/external-runs.md). */
/** An external run's (or a test run's, from the glodrik CLI) facts: where it came from, from which commit. */
function ExternalDetails({ j, inventory }: { j: Job; inventory?: Inventory }) {
  const x = j.external ?? {};
  const testRun = j.trigger === "cli";
  const mode = [x.check_mode && "check mode", x.diff && "diff"].filter(Boolean).join(", ");
  const tags = [...(x.tags ?? []), ...(x.skip_tags ?? []).map((t) => `not ${t}`)];
  return (
    <>
      <DescriptionListGroup>
        <DescriptionListTerm>Playbook</DescriptionListTerm>
        <DescriptionListDescription className="glodrik-mono">{j.playbook ?? j.template_name}</DescriptionListDescription>
      </DescriptionListGroup>
      <DescriptionListGroup>
        <DescriptionListTerm>Directory</DescriptionListTerm>
        <DescriptionListDescription className="glodrik-mono">{x.cwd || "–"}</DescriptionListDescription>
      </DescriptionListGroup>
      <DescriptionListGroup>
        <DescriptionListTerm>Commit</DescriptionListTerm>
        <DescriptionListDescription>
          {x.git?.commit ? (
            <>
              <span className="glodrik-mono" title={x.git.commit}>{x.git.branch ? `${x.git.branch} · ` : ""}{shortCommit(x.git.commit)}</span>
              {x.git.dirty && <> <Label isCompact color="orange">uncommitted changes</Label></>}
              {x.git.remote && <div className="glodrik-muted glodrik-small glodrik-mono">{x.git.remote}</div>}
            </>
          ) : "not a git repository"}
        </DescriptionListDescription>
      </DescriptionListGroup>
      <DescriptionListGroup>
        <DescriptionListTerm>Inventory</DescriptionListTerm>
        {testRun ? (
          <DescriptionListDescription>
            {inventory ? <Link to={`/inventories/${inventory.id}`}>{inventory.name}</Link> : j.inventory_id ? "not visible to you" : "–"}
          </DescriptionListDescription>
        ) : (
          <DescriptionListDescription className="glodrik-mono">{x.inventories?.length ? x.inventories.join(", ") : "–"}</DescriptionListDescription>
        )}
      </DescriptionListGroup>
      {(mode || tags.length > 0) && (
        <DescriptionListGroup>
          <DescriptionListTerm>Options</DescriptionListTerm>
          <DescriptionListDescription>{[mode, tags.length ? `tags: ${tags.join(", ")}` : ""].filter(Boolean).join(" · ")}</DescriptionListDescription>
        </DescriptionListGroup>
      )}
      {testRun ? (
        <DescriptionListGroup>
          <DescriptionListTerm>Uploaded</DescriptionListTerm>
          <DescriptionListDescription>
            {x.upload ? `${x.upload.files ?? "?"} files, ${formatBytes(x.upload.size)}` : "–"} from {x.controller ?? "?"}
            <span className="glodrik-muted"> · glodrik CLI {x.cli_version ?? ""}</span>
            {x.upload && <div className="glodrik-muted glodrik-small glodrik-mono" title="SHA-256 of the upload">{x.upload.sha256.slice(0, 16)}…</div>}
          </DescriptionListDescription>
        </DescriptionListGroup>
      ) : (
        <DescriptionListGroup>
          <DescriptionListTerm>Reported by</DescriptionListTerm>
          <DescriptionListDescription>
            glodrik.report {x.plugin_version ?? ""} · ansible-core {x.ansible_version ?? "?"}
            {x.token && <span className="glodrik-muted"> · token {x.token}</span>}
          </DescriptionListDescription>
        </DescriptionListGroup>
      )}
    </>
  );
}

/** Cancelling: a waiting or pending job at once, a running one through its worker (a sync also cancels the
 * jobs waiting for it). The dialog blueprint: the job as a row, what happens, "Keep running" beside the action. */
function CancelModal({ job, onClose, onDone }: { job: Job; onClose: () => void; onDone: () => void }) {
  const sync = job.kind !== "playbook";
  const Icon = sync ? SyncAltIcon : KIND_ICONS.job;
  return (
    <ConfirmModal title={sync ? "Cancel sync?" : "Cancel job?"} confirm={sync ? "Cancel sync" : "Cancel job"}
      icon={<BanIcon />} dismiss="Keep running" action={() => api.post(`/jobs/${job.id}/cancel`, {})}
      onClose={onClose} onDone={() => { onDone(); onClose(); }}>
      <ul className="glodrik-panel glodrik-dialog-list" aria-label={sync ? "Sync" : "Job"}>
        <li>
          <Icon className={toneClass(job.kind === "inventory_sync" ? "infra" : "automation")} aria-hidden />
          <span className="glodrik-break"><span className="glodrik-strong">{job.template_name}</span>
            <span className="glodrik-muted"> · #{job.number}</span></span>
          <span className="glodrik-dialog-chip"><StatusLabel status={job.status} /></span>
        </li>
      </ul>
      <p>{job.status === "running"
        ? "The worker stops it; tasks running on hosts right now may be cut off halfway."
        : "It won't run."}{sync && " Jobs waiting for this sync are canceled too."}</p>
    </ConfirmModal>
  );
}

/** "2 hosts added, 1 changed · 1 group removed": an inventory sync's changes. */
function changesText(c: InventoryChanges): string {
  const part = (noun: string, added: number, changed: number, removed: number) => {
    const bits = [added && `${added} added`, changed && `${changed} changed`, removed && `${removed} removed`]
      .filter(Boolean) as string[];
    return bits.length ? `${noun}: ${bits.join(", ")}` : null;
  };
  return [part("Hosts", c.hosts_added, c.hosts_changed, c.hosts_removed),
    part("Groups", c.groups_added, c.groups_changed, c.groups_removed)].filter(Boolean).join(" · ") || "No changes";
}

export function JobPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { filter, tab, update } = useJobParams();
  const job = useLoad((s) => api.get<Job>(`/jobs/${id}`, s), [id]);
  const hosts = useLoad((s) => api.get<JobHost[]>(`/jobs/${id}/hosts`, s), [id]);
  const tasks = useLoad((s) => api.get<JobTask[]>(`/jobs/${id}/tasks`, s), [id]);
  const templateId = job.data?.template_id;
  const template = useLoad((s) => (templateId ? api.get<Template>(`/templates/${templateId}`, s)
    : Promise.resolve(undefined)), [templateId]);
  const [now, setNow] = useState(Date.now());
  const finished = job.data ? FINISHED.includes(job.data.status) : false;
  const summarized = Boolean(job.data?.summarized_at);

  // While the job runs, and until it's summarized: status, duration, host and task results.
  const { reload: reloadJob } = job;
  const { reload: reloadHosts } = hosts;
  const { reload: reloadTasks } = tasks;
  const refresh = useCallback(() => { reloadJob(); reloadHosts(); reloadTasks(); }, [reloadJob, reloadHosts, reloadTasks]);
  useEffect(() => {
    if (!job.data || summarized) return;
    const t = setInterval(() => { refresh(); setNow(Date.now()); }, finished ? 2000 : 3000);
    return () => clearInterval(t);
  }, [job.data, finished, summarized, refresh]);

  const projectId = job.data?.project_id;
  const project = useLoad((s) => (projectId ? api.get<Project>(`/projects/${projectId}`, s).catch(() => undefined)
    : Promise.resolve(undefined)), [projectId]);
  const inventoryId = job.data?.kind === "inventory_sync" || job.data?.trigger === "cli" ? job.data.inventory_id : null;
  const inventory = useLoad((s) => (inventoryId ? api.get<Inventory>(`/inventories/${inventoryId}`, s).catch(() => undefined)
    : Promise.resolve(undefined)), [inventoryId]);
  // The inventory syncs a launch waits for; one the user can't see is named without a link.
  const syncIds = job.data?.inventory_sync_ids.join(",") ?? "";
  const inventorySyncs = useLoad((s) => Promise.all((syncIds ? syncIds.split(",") : []).map((sid) =>
    api.get<Job>(`/jobs/${sid}`, s).catch(() => sid))), [syncIds]);
  const [relaunchError, setRelaunchError] = useState<string | null>(null);
  const [canceling, setCanceling] = useState(false);
  const me = useContext(MeContext);

  /** Same limit and extra variables; a git job with its own commit (same) or the latest synced one. */
  async function relaunch(revision: "same" | "latest" = "same") {
    setRelaunchError(null);
    try {
      const next = await api.post<Job>(`/jobs/${id}/relaunch`, { revision });
      navigate(`/jobs/${next.id}`);
    } catch (e) {
      setRelaunchError(e instanceof Error ? e.message : String(e));
    }
  }

  const j = job.data;
  useBreadcrumb([{ label: j ? `${j.template_name} #${j.number}` : "…" }]);
  const hostRows = hosts.data ?? [];
  const taskRows = tasks.data ?? [];
  return (
    <>
        <PageSection>
          <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsCenter" }}>
            <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }}>
              <KindTitle kind="job">{j ? j.template_name : "Job"}{j && <span className="glodrik-muted"> #{j.number}</span>}</KindTitle>
              {j && <StatusLabel status={j.status} />}
              {j?.external && <Label color="teal">External</Label>}
              {j?.trigger === "cli" && <Label color="grey">Test run</Label>}
            </Flex>
            <Flex gap={{ default: "gapSm" }}>
              {j && !finished && (j.trigger === "cli" ? me?.username === j.launched_by || me?.is_admin
                : j.kind === "project_sync" ? can(project.data, "use")
                : j.kind === "inventory_sync" ? can(inventory.data, "use") : can(template.data, "run")) && (
                <Button variant="secondary" isDanger icon={<BanIcon />} isDisabled={Boolean(j.cancel_requested_at)}
                  onClick={() => setCanceling(true)}>
                  {j.cancel_requested_at ? "Canceling…" : "Cancel"}
                </Button>
              )}
              {((j?.kind === "project_sync" && can(project.data, "use"))
                || (j?.kind === "inventory_sync" && j.inventory_source_id && can(inventory.data, "use"))) && (
                <Button variant="secondary" icon={<RedoIcon />} onClick={() => void relaunch()}>Sync again</Button>
              )}
              {j?.kind === "playbook" && j?.template_id && can(template.data, "run") && (
                j.project_revision ? (
                  <RelaunchMenu job={j} latest={template.data?.project_id === j.project_id ? project.data?.revision : undefined}
                    syncsFirst={template.data?.branch ? `branch ${template.data.branch}`
                      : project.data?.update_on_launch && template.data?.project_id === j.project_id ? "the project" : null}
                    onRelaunch={(r) => void relaunch(r)} />
                ) : (
                  <Button variant="secondary" icon={<RedoIcon />} onClick={() => void relaunch()}>Launch again</Button>
                )
              )}
            </Flex>
          </Flex>
        </PageSection>
        <PageSection>
          {(job.error || relaunchError) && <Alert variant="danger" isInline title={job.error ?? relaunchError} />}
          {j && j.warnings.length > 0 && (
            <Alert variant="warning" isInline title={j.warnings.length === 1 ? "Warning" : `${j.warnings.length} warnings`}>
              {j.warnings.map((w) => <div key={w}>{w}</div>)}
            </Alert>
          )}
          {j?.status === "pending" && j.pending_reason && (
            <Alert variant="info" isInline title="Waiting for a worker">
              {j.pending_reason}
              {j.no_worker_since && <> · since {formatTime(j.no_worker_since)}. It ends with an error if no worker can take it in time.</>}
            </Alert>
          )}
          {canceling && j && <CancelModal job={j} onClose={() => setCanceling(false)} onDone={refresh} />}
          {j?.status === "running" && j.cancel_requested_at && (
            <Alert variant="info" isInline title={`Cancel requested by ${j.canceled_by ?? "someone"}`}>
              The worker is stopping the job.
            </Alert>
          )}
          {j?.status === "canceled" && (
            <Alert variant="info" isInline title={j.canceled_by ? `Canceled by ${j.canceled_by}` : "Canceled"}>
              {j.error}
            </Alert>
          )}
          {j?.error && j.status !== "canceled" && (
            <Alert variant="danger" isInline title={j.status === "failed"
              ? (j.kind === "project_sync" || j.kind === "inventory_sync" ? "Why the sync failed" : "Why it failed")
              : j.kind === "external" ? "The run ended without its result" : "The job couldn't run"}>
              <CodeBlock><CodeBlockCode>{j.error}</CodeBlockCode></CodeBlock>
            </Alert>
          )}
          {j && (
            <Card isPlain>
              <CardBody>
                <Flex alignItems={{ default: "alignItemsCenter" }} flexWrap={{ default: "wrap", xl: "nowrap" }}>
                  <FlexItem grow={{ default: "grow" }}>
                    <DescriptionList isHorizontal isCompact columnModifier={{ lg: "2Col" }}>
                      <DescriptionListGroup>
                        <DescriptionListTerm>Created</DescriptionListTerm>
                        <DescriptionListDescription>{formatTime(j.created_at)}</DescriptionListDescription>
                      </DescriptionListGroup>
                      <DescriptionListGroup>
                        <DescriptionListTerm>{j.kind === "external" ? "Run by" : "Launched by"}</DescriptionListTerm>
                        <DescriptionListDescription>
                          {j.trigger === "schedule" ? (
                            <>Schedule {j.schedule_id ? <Link to={`/schedules/${j.schedule_id}/edit`}>{j.schedule_name}</Link>
                              : <>{j.schedule_name} <span className="glodrik-muted">(deleted)</span></>}
                              <span className="glodrik-muted">, with {j.launched_by ?? "its owner"}'s rights</span></>
                          ) : j.launched_by ?? "unknown"}
                        </DescriptionListDescription>
                      </DescriptionListGroup>
                      <DescriptionListGroup>
                        <DescriptionListTerm>Duration</DescriptionListTerm>
                        <DescriptionListDescription>{formatDuration(j.started_at, j.finished_at, now) || "not started"}</DescriptionListDescription>
                      </DescriptionListGroup>
                      {j.external && <ExternalDetails j={j} inventory={inventory.data} />}
                      {j.project_branch && (
                        <DescriptionListGroup>
                          <DescriptionListTerm>Branch</DescriptionListTerm>
                          <DescriptionListDescription className="glodrik-mono">{j.project_branch}</DescriptionListDescription>
                        </DescriptionListGroup>
                      )}
                      {(j.sync_job_id || j.inventory_sync_ids.length > 0) && (
                        <DescriptionListGroup>
                          <DescriptionListTerm>{j.status === "waiting" ? "Waiting for" : "Synced first"}</DescriptionListTerm>
                          <DescriptionListDescription>
                            {j.sync_job_id && <Link to={`/jobs/${j.sync_job_id}`}>The project</Link>}
                            {(inventorySyncs.data ?? []).map((sj, i) => (
                              <span key={typeof sj === "string" ? sj : sj.id}>
                                {(i > 0 || j.sync_job_id) && " · "}
                                {typeof sj === "string" ? "An inventory source"
                                  : <Link to={`/jobs/${sj.id}`}>{sj.template_name}</Link>}
                              </span>
                            ))}
                          </DescriptionListDescription>
                        </DescriptionListGroup>
                      )}
                      {j.project_revision && (
                        <DescriptionListGroup>
                          <DescriptionListTerm>Commit</DescriptionListTerm>
                          <DescriptionListDescription className="glodrik-mono">
                            <span title={j.project_revision}>{shortCommit(j.project_revision)}</span>
                            {j.project_content_revision && (
                              <span className="glodrik-muted" title={j.project_content_revision}>
                                {" "}+ collections and roles ({shortCommit(j.project_content_revision)})
                              </span>
                            )}
                            {project.data && <> · <Link to={`/projects/${project.data.id}`}>{project.data.name}</Link></>}
                          </DescriptionListDescription>
                        </DescriptionListGroup>
                      )}
                      {j.project_submodules.length > 0 && (
                        <DescriptionListGroup>
                          <DescriptionListTerm>Submodules</DescriptionListTerm>
                          <DescriptionListDescription className="glodrik-mono">
                            {j.project_submodules.map((sm) => (
                              <div key={sm.path}>{sm.path} <span title={sm.commit}>{shortCommit(sm.commit)}</span></div>
                            ))}
                          </DescriptionListDescription>
                        </DescriptionListGroup>
                      )}
                      {j.kind !== "external" && (
                      <DescriptionListGroup>
                        <DescriptionListTerm>{j.strict_scope === false ? "Planned hosts" : "Hosts in scope"}</DescriptionListTerm>
                        <DescriptionListDescription>{j.scope.length ? j.scope.join(", ") : "–"}</DescriptionListDescription>
                      </DescriptionListGroup>
                      )}
                      {j.kind === "playbook" && j.strict_scope != null && (
                        <DescriptionListGroup>
                          <DescriptionListTerm>Scope</DescriptionListTerm>
                          <DescriptionListDescription>{j.strict_scope ? "strict: only the planned hosts"
                            : "the inventory and hosts added at run time, connected on demand"}</DescriptionListDescription>
                        </DescriptionListGroup>
                      )}
                      {j.timeout_seconds > 0 && (
                        <DescriptionListGroup>
                          <DescriptionListTerm>Timeout</DescriptionListTerm>
                          <DescriptionListDescription>{j.timeout_seconds} s</DescriptionListDescription>
                        </DescriptionListGroup>
                      )}
                      <DescriptionListGroup>
                        <DescriptionListTerm>Limit</DescriptionListTerm>
                        <DescriptionListDescription>{j.limit || "–"}</DescriptionListDescription>
                      </DescriptionListGroup>
                      {j.kind === "playbook" && (
                        <DescriptionListGroup>
                          <DescriptionListTerm>Extra variables</DescriptionListTerm>
                          <DescriptionListDescription>
                            {Object.keys(j.extra_vars).length || j.secret_var_names.length
                              ? <VarsView vars={{ ...j.extra_vars, ...Object.fromEntries(j.secret_var_names.map((n) => [n, SECRET])) }} />
                              : "–"}
                            {j.secret_var_names.length > 0 && (
                              <div className="glodrik-muted glodrik-small">
                                {j.secret_var_names.join(", ")}: secret survey answer{j.secret_var_names.length === 1 ? "" : "s"}, masked in the output
                              </div>
                            )}
                          </DescriptionListDescription>
                        </DescriptionListGroup>
                      )}
                      <DescriptionListGroup>
                        <DescriptionListTerm>Return code</DescriptionListTerm>
                        <DescriptionListDescription>{j.rc ?? "–"}</DescriptionListDescription>
                      </DescriptionListGroup>
                      {j.kind !== "external" && (<>
                      <DescriptionListGroup>
                        <DescriptionListTerm>Worker</DescriptionListTerm>
                        <DescriptionListDescription>{j.worker ?? (j.assigned_worker ? `assigned to ${j.assigned_worker}` : "–")}</DescriptionListDescription>
                      </DescriptionListGroup>
                      <DescriptionListGroup>
                        <DescriptionListTerm>EE digest</DescriptionListTerm>
                        <DescriptionListDescription className="glodrik-mono">{j.ee_digest ?? "–"}</DescriptionListDescription>
                      </DescriptionListGroup>
                      </>)}
                      {j.kind === "external" || j.trigger === "cli" ? null : j.kind === "inventory_sync" ? (
                        <>
                          <DescriptionListGroup>
                            <DescriptionListTerm>Inventory</DescriptionListTerm>
                            <DescriptionListDescription>
                              {inventory.data ? <Link to={`/inventories/${inventory.data.id}`}>{inventory.data.name}</Link>
                                : j.template_name}
                              {!j.inventory_source_id && <span className="glodrik-muted"> (source deleted)</span>}
                            </DescriptionListDescription>
                          </DescriptionListGroup>
                          <DescriptionListGroup>
                            <DescriptionListTerm>Changes</DescriptionListTerm>
                            <DescriptionListDescription>{j.inventory_changes ? changesText(j.inventory_changes) : "–"}</DescriptionListDescription>
                          </DescriptionListGroup>
                        </>
                      ) : j.kind === "project_sync" ? (
                        <DescriptionListGroup>
                          <DescriptionListTerm>Project</DescriptionListTerm>
                          <DescriptionListDescription>
                            {project.data ? <Link to={`/projects/${project.data.id}`}>{project.data.name}</Link>
                              : j.project_id ? j.template_name : `${j.template_name} (deleted)`}
                          </DescriptionListDescription>
                        </DescriptionListGroup>
                      ) : (
                      <DescriptionListGroup>
                        <DescriptionListTerm>Template</DescriptionListTerm>
                        <DescriptionListDescription>
                          {template.data ? (
                            <Link to={`/templates/${template.data.id}`}>
                              {pathLabel([...template.data.folder_path, template.data.name])}
                            </Link>
                          ) : j.template_id ? j.template_name : `${j.template_name} (deleted)`}
                        </DescriptionListDescription>
                      </DescriptionListGroup>
                      )}
                    </DescriptionList>
                  </FlexItem>
                  <FlexItem>
                    <Suspense fallback={null}>
                      <ResultsChart hosts={hostRows} onSelect={(s) => update({ status: [s], tab: "output" })} />
                    </Suspense>
                  </FlexItem>
                </Flex>
              </CardBody>
            </Card>
          )}
        </PageSection>
        <PageSection isFilled>
          <Tabs activeKey={tab} onSelect={(_e, k) => update({ tab: k as TabKey })} aria-label="Job details" mountOnEnter>
            <Tab eventKey="output" title={<TabTitleText>Output</TabTitleText>}>
              <OutputFilters hosts={hostRows} filter={filter} update={update} />
              {j && <Output jobId={id} filter={filter} finished={finished} deleted={Boolean(j.output_deleted_at)}
                onEnd={refresh} />}
            </Tab>
            <Tab eventKey="hosts" title={<TabTitleText>Hosts ({hostRows.length})</TabTitleText>}>
              <HostsTable hosts={hostRows} onShow={(host) => update({ host, tab: "output" })} />
            </Tab>
            <Tab eventKey="tasks" title={<TabTitleText>Tasks ({taskRows.length})</TabTitleText>}>
              <TasksTable tasks={taskRows} onShow={(task) => update({ task, tab: "output" })} />
            </Tab>
          </Tabs>
        </PageSection>
    </>
  );
}
