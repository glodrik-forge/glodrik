import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import {
  Alert, Button, EmptyState, EmptyStateBody, Flex, Modal, ModalBody, ModalFooter, ModalHeader,
  PageSection, SearchInput, Title, Toolbar, ToolbarContent, ToolbarGroup, ToolbarItem, Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import RedoIcon from "@patternfly/react-icons/dist/esm/icons/redo-icon";
import FolderIcon from "@patternfly/react-icons/dist/esm/icons/folder-icon";
import CodeBranchIcon from "@patternfly/react-icons/dist/esm/icons/code-branch-icon";
import { api, can, shortCommit, type Job, type Project, type ProjectStats } from "../api";
import GitIcon from "@patternfly/react-icons/dist/esm/icons/git-alt-icon";
import { FilterSelect } from "../components/FilterSelect";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { StateCell } from "../components/ProjectStatus";
import { formatAgo, formatTime, TIME_ZONE } from "../components/format";
import { useLoad } from "../components/useLoad";
import { useOrg } from "../org";
import { useOwners } from "../owners";
import { branchLabel, projectState, repoPath, STATE_LABELS, type ProjectState } from "../projects";
import { ChartCard, Legend, ShareBar, statusColors, TimeBars, useChartTokens } from "../charts";
import { dayList } from "./ProjectStats";
import "./project-list.css";

const REFRESH_MS = 2000;

const mayRun = (p: Project) => p.kind === "git" && can(p, "use") && projectState(p) !== "syncing";

/** "Sync all": only the projects the user may sync and that aren't syncing, after asking. */
function SyncAllModal({ projects, onClose, onDone }: {
  projects: Project[]; onClose: () => void; onDone: (failed: string[]) => void;
}) {
  const [busy, setBusy] = useState(false);
  async function run() {
    setBusy(true);
    const results = await Promise.allSettled(projects.map((p) => api.post<Job>(`/projects/${p.id}/sync`, {})));
    const failed = results.flatMap((r, i) => (r.status === "rejected"
      ? [`${projects[i].name}: ${r.reason instanceof Error ? r.reason.message : String(r.reason)}`] : []));
    onDone(failed);
  }
  return (
    <Modal variant="small" isOpen onClose={onClose} aria-labelledby="sync-all-title">
      <ModalHeader title={`Sync ${projects.length} ${projects.length === 1 ? "project" : "projects"}?`}
        labelId="sync-all-title" />
      <ModalBody>
        Each sync is a job of its own on a worker. Projects you may not sync and those already syncing are
        left out.
        <ul className="glodrik-sync-list">
          {projects.slice(0, 8).map((p) => <li key={p.id}>{p.name}</li>)}
          {projects.length > 8 && <li className="glodrik-muted">and {projects.length - 8} more</li>}
        </ul>
      </ModalBody>
      <ModalFooter>
        <Button onClick={() => void run()} isLoading={busy} isDisabled={busy}>Sync</Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

/** When the latest sync started, whatever came of it (its result is the status column). */
function LastSyncCell({ p }: { p: Project }) {
  const time = p.sync_started_at ?? p.synced_at;
  return time ? <Tooltip content={`Started ${formatTime(time)}`}><span tabIndex={0}>{formatAgo(time)}</span></Tooltip>
    : <span className="glodrik-muted">–</span>;
}

export function ProjectsPage() {
  const { current: org } = useOrg();
  const owners = useOwners();
  const navigate = useNavigate();
  const projects = useLoad((s) => (org ? api.get<Project[]>(`/projects?organization=${org.id}`, s)
    : Promise.resolve([])), [org?.id]);
  const [loadedAt, setLoadedAt] = useState<number | null>(null);
  const [syncAll, setSyncAll] = useState<Project[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [states, setStates] = useState<string[]>([]);
  const [branches, setBranches] = useState<string[]>([]);
  const [ownerFilter, setOwnerFilter] = useState<string[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  const all = useMemo(() => projects.data ?? [], [projects.data]);
  const busy = all.some((p) => projectState(p) === "syncing");
  useEffect(() => { if (projects.data) setLoadedAt(Date.now()); }, [projects.data]);
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(projects.reload, REFRESH_MS);
    return () => clearInterval(t);
  }, [busy, projects.reload]);

  const counts = useMemo(() => {
    const c: Record<ProjectState, number> = { synced: 0, syncing: 0, failed: 0, never: 0, local: 0 };
    all.forEach((p) => { c[projectState(p)] += 1; });
    return c;
  }, [all]);
  const branchOptions = useMemo(() => [...new Set(all.filter((p) => p.kind === "git").map(branchLabel))].sort()
    .map((b) => ({ value: b, label: b })), [all]);
  const ownerOptions = useMemo(() => [...new Set(all.map((p) => owners.ownerLabel(p)))].sort()
    .map((o) => ({ value: o, label: o })), [all, owners]);
  const stateOptions = (["synced", "syncing", "failed", "never", "local"] as ProjectState[])
    .filter((s) => s !== "local" || counts.local || states.includes(s)).map((s) => ({ value: s, label: STATE_LABELS[s] }));

  const q = search.trim().toLowerCase();
  const shown = all.filter((p) => (!q || [p.name, p.description, p.url, p.path, p.branch]
    .some((x) => x?.toLowerCase().includes(q)))
    && (!states.length || states.includes(projectState(p)))
    && (!branches.length || (p.kind === "git" && branches.includes(branchLabel(p))))
    && (!ownerFilter.length || ownerFilter.includes(owners.ownerLabel(p))));
  const paging = usePaging(shown, JSON.stringify([search, states, branches, ownerFilter]));
  const pageRows = paging.shown;
  const selectable = pageRows.filter(mayRun);
  const chosen = all.filter((p) => selected.has(p.id) && mayRun(p));
  const allSelected = selectable.length > 0 && selectable.every((p) => selected.has(p.id));
  const mayCreate = owners.teams.some((t) => can(t, "edit")) || owners.organizations.some((o) => can(o, "edit"));
  const filtered = !!(q || states.length || branches.length || ownerFilter.length);

  function toggle(id: string, on: boolean) {
    setSelected((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n; });
  }
  function clearFilters() {
    setSearch(""); setStates([]); setBranches([]); setOwnerFilter([]);
  }
  async function sync(p: Project) {
    setError(null);
    try {
      await api.post<Job>(`/projects/${p.id}/sync`, {});
      projects.reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  const keysHelp = useListKeys({
    table: "table.glodrik-projects", search: "input[aria-label='Find a project']",
    onNew: mayCreate ? () => navigate("/projects/new") : undefined,
    actions: {
      s: (i) => { const p = pageRows[i]; if (p && mayRun(p)) void sync(p); },
      x: (i) => { const p = pageRows[i]; if (p && mayRun(p)) toggle(p.id, !selected.has(p.id)); },
    },
    help: [
      { keys: ["s"], label: "Sync the project" },
      { keys: ["x"], label: "Select or unselect the project" },
      ...(mayCreate ? [{ keys: ["n"], label: "New project" }] : []),
    ],
  });

  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}>
          <div>
            <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapSm" }}>
              <Title headingLevel="h1">Projects</Title>
              {projects.data && <span className="glodrik-count-chip" aria-label={`${all.length} projects`}>{all.length}</span>}
            </Flex>
            <p className="glodrik-muted">Git repositories and local directories with playbooks, roles and collections.</p>
          </div>
          <Flex gap={{ default: "gapSm" }}>
            {all.some(mayRun) && (
              <Button variant="secondary" icon={<SyncIcon />} onClick={() => setSyncAll(all.filter(mayRun))}>
                Sync all
              </Button>
            )}
            {mayCreate && <Button onClick={() => navigate("/projects/new")}>New project</Button>}
          </Flex>
        </Flex>
        {all.length > 0 && (
          <ProjectCharts counts={counts} total={all.length} states={states} busy={busy} orgId={org?.id}
            onState={(st) => setStates(states.length === 1 && states[0] === st ? [] : [st])}
            refresh={busy ? <><span className="glodrik-live-dot" aria-hidden /> Refreshing every {REFRESH_MS / 1000} s while syncs run</>
              : loadedAt && <>As of {new Date(loadedAt).toLocaleTimeString()}
                <Button variant="plain" size="sm" aria-label="Refresh" icon={<RedoIcon />} onClick={projects.reload} /></>} />
        )}
      </PageSection>
      <PageSection isFilled>
        {(projects.error || error) && <Alert variant="danger" isInline title={projects.error ?? error} className="pf-v6-u-mb-md" />}
        {projects.data && !all.length ? (
          <EmptyState titleText="No projects yet" headingLevel="h2">
            <EmptyStateBody>A project is a git repository with playbooks. Sync it, then use it in templates.</EmptyStateBody>
          </EmptyState>
        ) : (
          <div className="glodrik-panel">
            <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput aria-label="Find a project" placeholder="Find by name, URL or branch" value={search}
                    onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} style={{ minWidth: "18rem" }} />
                </ToolbarItem>
                <ToolbarGroup variant="filter-group">
                  <FilterSelect category="Status" options={stateOptions} chosen={states} onChange={setStates} />
                  {branchOptions.length > 0 && (
                    <FilterSelect category="Branch" options={branchOptions} chosen={branches} onChange={setBranches} />
                  )}
                  {ownerOptions.length > 1 && (
                    <FilterSelect category="Owner" options={ownerOptions} chosen={ownerFilter} onChange={setOwnerFilter} />
                  )}
                </ToolbarGroup>
                {chosen.length > 0 && (
                  <ToolbarItem>
                    <Button variant="secondary" icon={<SyncIcon />} onClick={() => setSyncAll(chosen)}>
                      Sync {chosen.length} selected
                    </Button>
                  </ToolbarItem>
                )}
              </ToolbarContent>
            </Toolbar>
            <Table aria-label="Projects" className="glodrik-projects">
              <Thead>
                <Tr>
                  <Th screenReaderText="Select" select={{
                    isSelected: allSelected, isHeaderSelectDisabled: !selectable.length,
                    onSelect: (_e, on) => selectable.forEach((p) => toggle(p.id, on)),
                  }} />
                  <Th width={35}>Project</Th>
                  <Th modifier="nowrap">Branch and commit</Th>
                  <Th modifier="nowrap">Last sync</Th>
                  <Th width={15}>Status</Th>
                  <Th screenReaderText="Actions" />
                </Tr>
              </Thead>
              <Tbody>
                {pageRows.map((p, i) => {
                  const state = projectState(p);
                  return (
                    <Tr key={p.id} className={`glodrik-project-row${state === "failed" ? " glodrik-row-failed" : ""}`}>
                      <Td select={{ rowIndex: i, isSelected: selected.has(p.id), isDisabled: !mayRun(p),
                        onSelect: (_e, on) => toggle(p.id, on) }} />
                      <Td dataLabel="Project">
                        <div className="glodrik-project-identity">
                          <span className="glodrik-project-icon" aria-hidden="true">{p.kind === "git" ? <GitIcon /> : <FolderIcon />}</span>
                          <div className="glodrik-project-name">
                            <Link to={`/projects/${p.id}`} className="glodrik-strong">{p.name}</Link>
                            <div className="glodrik-muted glodrik-small glodrik-mono glodrik-ellipsis" title={p.url ?? p.path ?? ""}>
                              {p.kind === "git" ? repoPath(p.url) : p.path}
                            </div>
                            {p.description && <div className="glodrik-muted glodrik-small glodrik-ellipsis">{p.description}</div>}
                            {state === "failed" && p.sync_error && (
                              <div className="glodrik-danger-text glodrik-small glodrik-ellipsis" title={p.sync_error}>{p.sync_error}</div>
                            )}
                          </div>
                        </div>
                      </Td>
                      <Td dataLabel="Branch and commit" modifier="nowrap">
                        {p.kind === "git" ? (
                          <span className="glodrik-project-revision">
                            <CodeBranchIcon aria-hidden="true" />
                            {p.branch || p.synced_branch ? (
                              <span className="glodrik-project-branch glodrik-mono"
                                title={p.branch ? undefined : "The repository's default branch"}>{branchLabel(p)}</span>
                            ) : <span className="glodrik-muted">default branch</span>}
                            {p.revision && <>
                              <span className="glodrik-muted" aria-hidden="true">/</span>
                              <span className="glodrik-mono glodrik-muted" title={p.revision}>{shortCommit(p.revision).slice(0, 8)}</span>
                            </>}
                          </span>
                        ) : <span className="glodrik-muted">–</span>}
                      </Td>
                      <Td dataLabel="Last sync" modifier="nowrap"><LastSyncCell p={p} /></Td>
                      <Td dataLabel="Status"><StateCell p={p} /></Td>
                      <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                        {p.kind === "git" && can(p, "use") && (
                          state === "failed"
                            ? <Button variant="secondary" size="sm" icon={<RedoIcon />} onClick={() => void sync(p)}>Retry</Button>
                            : <Button variant="secondary" size="sm" icon={<SyncIcon />} isDisabled={state === "syncing"}
                                onClick={() => void sync(p)}>Sync</Button>
                        )}
                      </Td>
                    </Tr>
                  );
                })}
              </Tbody>
            </Table>
            {projects.data && !shown.length && (
              <EmptyState titleText="No project matches" headingLevel="h2" variant="sm">
                <EmptyStateBody>
                  {filtered && <Button variant="link" isInline onClick={clearFilters}>Clear the filters</Button>}
                </EmptyStateBody>
              </EmptyState>
            )}
          </div>
        )}
        {all.length > 0 && <TableFooter {...paging.footer} noun={["project", "projects"]} notes={keysHelp.hint} />}
      </PageSection>
      {syncAll && (
        <SyncAllModal projects={syncAll} onClose={() => setSyncAll(null)}
          onDone={(failed) => {
            setSyncAll(null);
            setSelected(new Set());
            setError(failed.length ? `Not started: ${failed.join("; ")}` : null);
            projects.reload();
          }} />
      )}
      {keysHelp.dialog}
    </>
  );
}

const DAY = 24 * 3600e3;

/** Above the list: the projects by state as one bar, its legend filtering the list; and the syncs of the last 7
 * days per day by result (GET /api/projects/sync-activity). */
function ProjectCharts({ counts, total, states, onState, refresh, busy, orgId }: {
  counts: Record<ProjectState, number>; total: number; states: string[]; onState: (s: ProjectState) => void;
  refresh: React.ReactNode; busy: boolean; orgId: string | undefined;
}) {
  const t = useChartTokens();
  const colors: Record<ProjectState, string> = { synced: t.success, syncing: t.info, failed: t.danger, never: t.neutral, local: t.teal };
  const parts = (["synced", "syncing", "failed", "never", "local"] as ProjectState[])
    .filter((st) => st !== "local" || counts.local)
    .map((st) => ({ key: st, label: STATE_LABELS[st], color: colors[st], value: counts[st] }));
  // The last 7 days: today and the 6 before, in the viewer's time zone; again once running syncs are done.
  const [span] = useState(() => {
    const end = Math.ceil(Date.now() / 60e3) * 60e3;
    const first = new Date(end - 6 * DAY);
    first.setHours(0, 0, 0, 0);
    return { start: first.getTime(), end };
  });
  const activity = useLoad((sig) => {
    const q = new URLSearchParams({ start: new Date(span.start).toISOString(), end: new Date(span.end).toISOString(), tz: TIME_ZONE });
    if (orgId) q.set("organization", orgId);
    return api.get<ProjectStats["days"]>(`/projects/sync-activity?${q}`, sig);
  }, [orgId, busy, span]);
  const days = useMemo(() => dayList(activity.data, span.start, span.end), [activity.data, span]);
  const series = (["successful", "failed"] as const).map((k) => ({
    key: k, label: k, color: statusColors(t)[k]!, data: days.map((d) => d[k]),
  }));
  const sum = (k: "successful" | "failed") => days.reduce((n, d) => n + d[k], 0);
  return (
    <div className="glodrik-stats-row glodrik-stats-row-two glodrik-project-charts">
      <ChartCard title="Project sync health" subtitle={<>Current status · {total} project{total === 1 ? "" : "s"}</>}
        aside={<span className="glodrik-refresh glodrik-small">{refresh}</span>}>
        <div className="glodrik-share">
          <ShareBar parts={parts} label="Projects by state" onPartClick={(k) => onState(k as ProjectState)} />
          <Legend direction="row" label="Projects by state: filter the list" selected={states}
            items={parts} onSelect={(k) => onState(k as ProjectState)} />
        </div>
      </ChartCard>
      <ChartCard title="Sync activity" aside="Last 7 days"
        legend={series.map((x) => ({ key: x.key, label: x.label, color: x.color, value: sum(x.key) }))}>
        {activity.error ? <p className="glodrik-muted">{activity.error}</p>
          : <TimeBars labels={days.map((d) => d.label)} series={series} height={150} showValues
              label="Syncs per day of the last 7 days, by result" />}
      </ChartCard>
    </div>
  );
}
