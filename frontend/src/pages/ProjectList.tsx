import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import {
  Alert, Button, EmptyState, EmptyStateBody, Flex, MenuToggle, Modal, ModalBody, ModalFooter, ModalHeader,
  PageSection, Pagination, SearchInput, Select, SelectList, SelectOption, Title, Toolbar, ToolbarContent,
  ToolbarFilter, ToolbarGroup, ToolbarItem, Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import RedoIcon from "@patternfly/react-icons/dist/esm/icons/redo-icon";
import FolderIcon from "@patternfly/react-icons/dist/esm/icons/folder-icon";
import CodeBranchIcon from "@patternfly/react-icons/dist/esm/icons/code-branch-icon";
import { api, can, shortCommit, type Job, type Project } from "../api";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-check-circle-icon";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import CircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-circle-icon";
import InProgressIcon from "@patternfly/react-icons/dist/esm/icons/in-progress-icon";
import BanIcon from "@patternfly/react-icons/dist/esm/icons/ban-icon";
import GitIcon from "@patternfly/react-icons/dist/esm/icons/git-alt-icon";
import { formatAgo, formatTime } from "../components/format";
import { useLoad } from "../components/useLoad";
import { useOrg } from "../org";
import { useOwners } from "../owners";
import { branchLabel, projectState, repoPath, STATE_LABELS, type ProjectState } from "../projects";
import { ProjectModal } from "./Projects";
import "./project-list.css";

const COUNTED: ProjectState[] = ["synced", "syncing", "failed", "never"];
const PER_PAGE = [10, 20, 50, 100];
const REFRESH_MS = 2000;

const mayRun = (p: Project) => p.kind === "git" && can(p, "use") && projectState(p) !== "syncing";

/** A multiple choice filter in the toolbar: a menu of options with checkboxes, its choices as labels. */
function FilterSelect({ category, options, chosen, onChange }: {
  category: string; options: { value: string; label: string }[]; chosen: string[];
  onChange: (chosen: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const label = (v: string) => options.find((o) => o.value === v)?.label ?? v;
  return (
    <ToolbarFilter categoryName={category} labels={chosen.map((v) => ({ key: v, node: label(v) }))}
      deleteLabel={(_c, l) => onChange(chosen.filter((v) => v !== (typeof l === "string" ? l : l.key)))}
      deleteLabelGroup={() => onChange([])}>
      <Select role="menu" isOpen={open} onOpenChange={setOpen} selected={chosen}
        onSelect={(_e, v) => {
          const value = String(v);
          onChange(chosen.includes(value) ? chosen.filter((x) => x !== value) : [...chosen, value]);
        }}
        toggle={(ref) => (
          <MenuToggle ref={ref} onClick={() => setOpen((o) => !o)} isExpanded={open}
            badge={chosen.length ? <span className="sindri-filter-count">{chosen.length}</span> : undefined}>
            {category}
          </MenuToggle>
        )}>
        <SelectList>
          {options.map((o) => (
            <SelectOption key={o.value} value={o.value} hasCheckbox isSelected={chosen.includes(o.value)}>
              {o.label}
            </SelectOption>
          ))}
        </SelectList>
      </Select>
    </ToolbarFilter>
  );
}

/** A running sync's step of the sync playbook, or a bar without a number when there's nothing to go by
 * (git reports no overall progress; none is made up). */
function SyncProgress({ p }: { p: Project }) {
  const st = p.sync_step;
  if (p.sync_status !== "running") {
    return <div className="sindri-muted sindri-small">Waiting for a worker</div>;
  }
  const known = st && st.steps;
  return (
    <div className="sindri-sync-progress">
      <div className={`sindri-bar${known ? "" : " sindri-bar-indeterminate"}`} role="progressbar"
        aria-label={`Sync of ${p.name}`} aria-valuemin={known ? 0 : undefined}
        aria-valuemax={known ? st.steps! : undefined} aria-valuenow={known ? st.step : undefined}
        aria-valuetext={st ? `step ${st.step}${st.steps ? ` of ${st.steps}` : ""}: ${st.task ?? ""}` : "starting"}>
        <span style={known ? { width: `${(100 * st.step) / st.steps!}%` } : undefined} />
      </div>
      <div className="sindri-muted sindri-small sindri-ellipsis" title={st?.task ?? undefined}>
        {st ? <>Step {st.step}{st.steps ? ` of ${st.steps}` : ""}{st.task ? `: ${st.task}` : ""}</> : "Starting"}
      </div>
    </div>
  );
}

function StateCell({ p }: { p: Project }) {
  const state = projectState(p);
  // The status is the state the project is counted and filtered by. A canceled last sync leaves the
  // commit before it in use (synced) or none (not synced), and is noted below.
  const canceled = p.sync_status === "canceled";
  const label = state === "failed" ? "Sync failed" : STATE_LABELS[state];
  const icon = state === "synced" ? <CheckCircleIcon /> : state === "failed" ? <ExclamationCircleIcon />
    : state === "syncing" ? <InProgressIcon /> : <CircleIcon />;
  const status = <span className={`sindri-project-status sindri-project-status-${state}`}>{icon}{label}</span>;
  return (
    <div>
      {p.sync_job_id ? <Link className="sindri-project-status-link" to={`/jobs/${p.sync_job_id}`}>{status}</Link> : status}
      {state === "syncing" && <SyncProgress p={p} />}
      {canceled && (
        <div className="sindri-project-status-note sindri-muted sindri-small"><BanIcon /> Last sync canceled</div>
      )}
    </div>
  );
}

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
        <ul className="sindri-sync-list">
          {projects.slice(0, 8).map((p) => <li key={p.id}>{p.name}</li>)}
          {projects.length > 8 && <li className="sindri-muted">and {projects.length - 8} more</li>}
        </ul>
      </ModalBody>
      <ModalFooter>
        <Button onClick={() => void run()} isLoading={busy} isDisabled={busy}>Sync</Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

export function ProjectsPage() {
  const { current: org } = useOrg();
  const owners = useOwners();
  const navigate = useNavigate();
  const projects = useLoad((s) => (org ? api.get<Project[]>(`/projects?organization=${org.id}`, s)
    : Promise.resolve([])), [org?.id]);
  const [loadedAt, setLoadedAt] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const [syncAll, setSyncAll] = useState<Project[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [states, setStates] = useState<string[]>([]);
  const [branches, setBranches] = useState<string[]>([]);
  const [ownerFilter, setOwnerFilter] = useState<string[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(20);

  const all = useMemo(() => projects.data ?? [], [projects.data]);
  const busy = all.some((p) => projectState(p) === "syncing");
  useEffect(() => { if (projects.data) setLoadedAt(Date.now()); }, [projects.data]);
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(projects.reload, REFRESH_MS);
    return () => clearInterval(t);
  }, [busy, projects.reload]);
  useEffect(() => setPage(1), [search, states, branches, ownerFilter, perPage]);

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
  const pageRows = shown.slice((page - 1) * perPage, page * perPage);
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

  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}>
          <div>
            <Title headingLevel="h1">Projects</Title>
            <p className="sindri-muted">Git repositories and local directories with playbooks, roles and collections.</p>
          </div>
          <Flex gap={{ default: "gapSm" }}>
            {all.some(mayRun) && (
              <Button variant="secondary" icon={<SyncIcon />} onClick={() => setSyncAll(all.filter(mayRun))}>
                Sync all
              </Button>
            )}
            {mayCreate && <Button onClick={() => setCreating(true)}>New project</Button>}
          </Flex>
        </Flex>
        {all.length > 0 && (
          <Flex className="sindri-counts" gap={{ default: "gapMd" }} alignItems={{ default: "alignItemsCenter" }}>
            {COUNTED.map((s) => (
              <button key={s} type="button" className={`sindri-count sindri-count-${s}`}
                aria-pressed={states.length === 1 && states[0] === s}
                onClick={() => setStates(states.length === 1 && states[0] === s ? [] : [s])}>
                <span className="sindri-count-number">{counts[s]}</span>
                <span className="sindri-count-label">{STATE_LABELS[s]}</span>
              </button>
            ))}
            {counts.local > 0 && (
              <button type="button" className="sindri-count sindri-count-local"
                aria-pressed={states.length === 1 && states[0] === "local"}
                onClick={() => setStates(states.length === 1 && states[0] === "local" ? [] : ["local"])}>
                <span className="sindri-count-number">{counts.local}</span>
                <span className="sindri-count-label">Local</span>
              </button>
            )}
            <span className="sindri-refresh sindri-muted sindri-small">
              {busy ? <><span className="sindri-live-dot" aria-hidden /> Refreshing every {REFRESH_MS / 1000} s while syncs run</>
                : loadedAt && <>As of {new Date(loadedAt).toLocaleTimeString()}
                  <Button variant="plain" size="sm" aria-label="Refresh" icon={<RedoIcon />} onClick={projects.reload} /></>}
            </span>
          </Flex>
        )}
      </PageSection>
      <PageSection isFilled>
        {(projects.error || error) && <Alert variant="danger" isInline title={projects.error ?? error} className="pf-v6-u-mb-md" />}
        {projects.data && !all.length ? (
          <EmptyState titleText="No projects yet" headingLevel="h2">
            <EmptyStateBody>A project is a git repository with playbooks. Sync it, then use it in templates.</EmptyStateBody>
          </EmptyState>
        ) : (
          <div className="sindri-panel">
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
                <ToolbarItem variant="pagination" align={{ default: "alignEnd" }}>
                  <Pagination itemCount={shown.length} perPage={perPage} page={page} isCompact
                    perPageOptions={PER_PAGE.map((n) => ({ title: String(n), value: n }))}
                    onSetPage={(_e, n) => setPage(n)} onPerPageSelect={(_e, n) => setPerPage(n)} />
                </ToolbarItem>
              </ToolbarContent>
            </Toolbar>
            <Table aria-label="Projects" className="sindri-projects">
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
                    <Tr key={p.id} className={`sindri-project-row sindri-project-row-${state}`}>
                      <Td select={{ rowIndex: i, isSelected: selected.has(p.id), isDisabled: !mayRun(p),
                        onSelect: (_e, on) => toggle(p.id, on) }} />
                      <Td dataLabel="Project">
                        <div className="sindri-project-identity">
                          <span className="sindri-project-icon" aria-hidden="true">{p.kind === "git" ? <GitIcon /> : <FolderIcon />}</span>
                          <div className="sindri-project-name">
                            <Link to={`/projects/${p.id}`} className="sindri-strong">{p.name}</Link>
                            <div className="sindri-muted sindri-small sindri-mono sindri-ellipsis" title={p.url ?? p.path ?? ""}>
                              {p.kind === "git" ? repoPath(p.url) : p.path}
                            </div>
                            {p.description && <div className="sindri-muted sindri-small sindri-ellipsis">{p.description}</div>}
                            {state === "failed" && p.sync_error && (
                              <div className="sindri-danger-text sindri-small sindri-ellipsis" title={p.sync_error}>{p.sync_error}</div>
                            )}
                          </div>
                        </div>
                      </Td>
                      <Td dataLabel="Branch and commit" modifier="nowrap">
                        {p.kind === "git" ? (
                          <span className="sindri-project-revision">
                            <CodeBranchIcon aria-hidden="true" />
                            {p.branch || p.synced_branch ? (
                              <span className="sindri-project-branch sindri-mono"
                                title={p.branch ? undefined : "The repository's default branch"}>{branchLabel(p)}</span>
                            ) : <span className="sindri-muted">default branch</span>}
                            {p.revision && <>
                              <span className="sindri-muted" aria-hidden="true">/</span>
                              <span className="sindri-mono sindri-muted" title={p.revision}>{shortCommit(p.revision).slice(0, 8)}</span>
                            </>}
                          </span>
                        ) : <span className="sindri-muted">–</span>}
                      </Td>
                      <Td dataLabel="Last sync" modifier="nowrap">
                        {p.synced_at ? <Tooltip content={formatTime(p.synced_at)}><span tabIndex={0}>{formatAgo(p.synced_at)}</span></Tooltip>
                          : <span className="sindri-muted">–</span>}
                      </Td>
                      <Td dataLabel="Status"><StateCell p={p} /></Td>
                      <Td dataLabel="Actions" isActionCell className="sindri-row-action">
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
            {shown.length > perPage && (
              <Pagination itemCount={shown.length} perPage={perPage} page={page} variant="bottom"
                perPageOptions={PER_PAGE.map((n) => ({ title: String(n), value: n }))}
                onSetPage={(_e, n) => setPage(n)} onPerPageSelect={(_e, n) => setPerPage(n)} />
            )}
          </div>
        )}
      </PageSection>
      {creating && (
        <ProjectModal owners={owners} onClose={() => setCreating(false)}
          onDone={(p) => navigate(`/projects/${p.id}`)} />
      )}
      {syncAll && (
        <SyncAllModal projects={syncAll} onClose={() => setSyncAll(null)}
          onDone={(failed) => {
            setSyncAll(null);
            setSelected(new Set());
            setError(failed.length ? `Not started: ${failed.join("; ")}` : null);
            projects.reload();
          }} />
      )}
    </>
  );
}
