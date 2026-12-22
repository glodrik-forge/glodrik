// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  Flex,
  PageSection,
  SearchInput,
  Title,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import CodeBranchIcon from "@patternfly/react-icons/dist/esm/icons/code-branch-icon";
import FolderIcon from "@patternfly/react-icons/dist/esm/icons/folder-icon";
import GitIcon from "@patternfly/react-icons/dist/esm/icons/git-alt-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import RedoIcon from "@patternfly/react-icons/dist/esm/icons/redo-icon";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api, can, type Job, type Project, shortCommit } from "../api";
import { CopyModal } from "../components/CopyModal";
import { CreateFirst } from "../components/CreateFirst";
import { FilterSelect } from "../components/FilterSelect";
import { formatAgo, formatTime } from "../components/format";
import { LiveUpdates } from "../components/LiveUpdates";
import { StateCell } from "../components/ProjectStatus";
import { RowActions } from "../components/RowActions";
import { SyncAllModal } from "../components/SyncAllModal";
import { SyncCharts } from "../components/SyncCharts";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { LIVE_REFRESH_MS, SYNC_REFRESH_MS, useLiveRefresh } from "../components/useLiveRefresh";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { useUrlSearch } from "../components/useUrlSearch";
import { toneClass } from "../kindIcons";
import { useOrg } from "../org";
import { useInTeam, useOwners } from "../owners";
import { branchLabel, type ProjectState, projectState, STATE_LABELS } from "../projects";
import { DeleteProjectModal } from "./ProjectDetail";
import "./project-list.css";

/** The status column's order: what needs a look first. */
const STATE_ORDER: ProjectState[] = ["failed", "syncing", "never", "synced", "local"];

const mayRun = (p: Project) => p.kind === "git" && can(p, "use") && projectState(p) !== "syncing";

/** When the latest sync started, whatever came of it (its result is the status column). */
function LastSyncCell({ p }: { p: Project }) {
  const time = p.sync_started_at ?? p.synced_at;
  return time ? (
    <Tooltip content={`Started ${formatTime(time)}`}>
      <span tabIndex={0}>{formatAgo(time)}</span>
    </Tooltip>
  ) : (
    <span className="glodrik-muted">–</span>
  );
}

export function ProjectsPage() {
  const { current: org } = useOrg();
  const owners = useOwners();
  const navigate = useNavigate();
  const projects = useInTeam(
    useLoad(
      (s) =>
        org ? api.get<Project[]>(`/projects?organization=${org.id}`, s) : Promise.resolve([]),
      [org?.id],
    ),
    owners,
  );
  const [live, setLive] = useState(true);
  const [tick, setTick] = useState(0);
  const [syncAll, setSyncAll] = useState<{ projects: Project[]; skipped: number } | null>(null);
  const [deleting, setDeleting] = useState<Project | null>(null);
  const [copying, setCopying] = useState<Project | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useUrlSearch();
  const [states, setStates] = useState<string[]>([]);
  const [branches, setBranches] = useState<string[]>([]);
  const [ownerFilter, setOwnerFilter] = useState<string[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  const all = useMemo(() => projects.data ?? [], [projects.data]);
  const busy = all.some((p) => projectState(p) === "syncing");
  useLiveRefresh(live, busy ? SYNC_REFRESH_MS : LIVE_REFRESH_MS, () => {
    projects.reload();
    setTick((n) => n + 1);
  });
  const branchOptions = useMemo(
    () =>
      [...new Set(all.filter((p) => p.kind === "git").map(branchLabel))]
        .sort()
        .map((b) => ({ value: b, label: b })),
    [all],
  );
  const ownerOptions = useMemo(
    () =>
      [...new Set(all.map((p) => owners.ownerLabel(p)))]
        .sort()
        .map((o) => ({ value: o, label: o })),
    [all, owners],
  );

  const q = search.trim().toLowerCase();
  // The charts count what all the filters leave, the status filter too (its legend sets it); the status filter's
  // choices count without it, so choosing one doesn't hide the others.
  const matching = all.filter(
    (p) =>
      (!q ||
        [p.name, p.description, p.url, p.path, p.branch].some((x) =>
          x?.toLowerCase().includes(q),
        )) &&
      (!branches.length || (p.kind === "git" && branches.includes(branchLabel(p)))) &&
      (!ownerFilter.length || ownerFilter.includes(owners.ownerLabel(p))),
  );
  const shown = matching.filter((p) => !states.length || states.includes(projectState(p)));
  const countOf = (list: Project[]) => {
    const c: Record<ProjectState, number> = {
      synced: 0,
      syncing: 0,
      failed: 0,
      never: 0,
      local: 0,
    };
    list.forEach((p) => {
      c[projectState(p)] += 1;
    });
    return c;
  };
  const counts = countOf(matching);
  const shownCounts = countOf(shown);
  const stateOptions = (["synced", "syncing", "failed", "never", "local"] as ProjectState[])
    .filter((s) => s !== "local" || counts.local || states.includes(s))
    .map((s) => ({ value: s, label: STATE_LABELS[s] }));
  // Sortable by its columns (useSort), as every list sorted in the browser.
  const { sorted, th } = useSort(
    shown,
    {
      name: (p) => p.name,
      branch: (p) => (p.kind === "git" ? branchLabel(p) : null),
      last: (p) => {
        const at = p.sync_started_at ?? p.synced_at;
        return at ? -Date.parse(at) : null;
      },
      status: (p) => STATE_ORDER.indexOf(projectState(p)),
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, JSON.stringify([search, states, branches, ownerFilter]));
  const pageRows = paging.shown;
  const selectable = pageRows.filter(mayRun);
  const chosen = all.filter((p) => selected.has(p.id) && mayRun(p));
  const allSelected = selectable.length > 0 && selectable.every((p) => selected.has(p.id));
  const mayCreate =
    owners.teams.some((t) => can(t, "edit")) || owners.organizations.some((o) => can(o, "edit"));
  const filtered = !!(q || states.length || branches.length || ownerFilter.length);

  function toggle(id: string, on: boolean) {
    setSelected((s) => {
      const n = new Set(s);
      if (on) n.add(id);
      else n.delete(id);
      return n;
    });
  }
  function clearFilters() {
    setSearch("");
    setStates([]);
    setBranches([]);
    setOwnerFilter([]);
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

  useListKeys({
    table: "table.glodrik-projects",
    search: "input[aria-label='Find a project']",
    onNew: mayCreate ? () => navigate("/projects/new") : undefined,
    actions: {
      s: (i) => {
        const p = pageRows[i];
        if (p && mayRun(p)) void sync(p);
      },
      x: (i) => {
        const p = pageRows[i];
        if (p && mayRun(p)) toggle(p.id, !selected.has(p.id));
      },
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
        <Flex
          justifyContent={{ default: "justifyContentSpaceBetween" }}
          alignItems={{ default: "alignItemsFlexStart" }}
        >
          <div>
            <Title headingLevel="h1">Projects</Title>
            <p className="glodrik-muted">
              Git repositories and local directories with playbooks, roles and collections.
            </p>
          </div>
          <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}>
            <LiveUpdates
              active={live}
              onToggle={() => setLive((on) => !on)}
              interval={busy ? SYNC_REFRESH_MS : LIVE_REFRESH_MS}
            />
            {all.some(mayRun) && (
              <Button
                variant="secondary"
                icon={<SyncIcon />}
                onClick={() =>
                  setSyncAll({
                    projects: all.filter(mayRun),
                    skipped: all.filter((p) => p.kind === "git" && !mayRun(p)).length,
                  })
                }
              >
                Sync all
              </Button>
            )}
            {mayCreate && (
              <Button icon={<PlusIcon />} onClick={() => navigate("/projects/new")}>
                New project
              </Button>
            )}
          </Flex>
        </Flex>
        {all.length > 0 && (
          <SyncCharts
            title="Project source status"
            label="Projects"
            activity="/projects/sync-activity"
            groupBy="project"
            counts={shownCounts}
            hasLocal={counts.local > 0}
            only={shown.map((p) => p.id)}
            states={states}
            orgId={org?.id}
            refresh={busy ? "syncing" : tick}
            onState={(st) => setStates(states.length === 1 && states[0] === st ? [] : [st])}
          />
        )}
      </PageSection>
      <PageSection isFilled>
        {(projects.error || error) && (
          <Alert
            variant="danger"
            isInline
            title={projects.error ?? error}
            className="pf-v6-u-mb-md"
          />
        )}
        {projects.data && !all.length ? (
          <EmptyState titleText="No projects yet" headingLevel="h2">
            {mayCreate && <CreateFirst what="project" />}
          </EmptyState>
        ) : (
          <div className="glodrik-panel">
            <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput
                    aria-label="Find a project"
                    placeholder="Find by name, URL or branch"
                    value={search}
                    onChange={(_e, v) => setSearch(v)}
                    onClear={() => setSearch("")}
                    style={{ minWidth: "18rem" }}
                  />
                </ToolbarItem>
                <ToolbarGroup variant="filter-group">
                  <FilterSelect
                    category="Status"
                    options={stateOptions}
                    chosen={states}
                    onChange={setStates}
                  />
                  {branchOptions.length > 0 && (
                    <FilterSelect
                      category="Branch"
                      options={branchOptions}
                      chosen={branches}
                      onChange={setBranches}
                    />
                  )}
                  {ownerOptions.length > 1 && (
                    <FilterSelect
                      category="Owner"
                      options={ownerOptions}
                      chosen={ownerFilter}
                      onChange={setOwnerFilter}
                    />
                  )}
                </ToolbarGroup>
                {chosen.length > 0 && (
                  <ToolbarItem>
                    <Button
                      variant="secondary"
                      icon={<SyncIcon />}
                      onClick={() => setSyncAll({ projects: chosen, skipped: 0 })}
                    >
                      Sync {chosen.length} selected
                    </Button>
                  </ToolbarItem>
                )}
              </ToolbarContent>
            </Toolbar>
            <Table
              aria-label="Projects"
              className="glodrik-projects glodrik-fixed-table glodrik-stacked-actions"
            >
              <Thead>
                <Tr>
                  <Th
                    screenReaderText="Select"
                    className="glodrik-col-select"
                    select={{
                      isSelected: allSelected,
                      isHeaderSelectDisabled: !selectable.length,
                      onSelect: (_e, on) => {
                        for (const p of selectable) toggle(p.id, on);
                      },
                    }}
                  />
                  <Th sort={th("name")}>Project</Th>
                  <Th sort={th("branch")} className="glodrik-col-revision">
                    Branch and commit
                  </Th>
                  <Th sort={th("last")} className="glodrik-col-last-sync">
                    Last sync
                  </Th>
                  <Th sort={th("status")} className="glodrik-col-sync-status">
                    Status
                  </Th>
                  <Th screenReaderText="Actions" className="glodrik-col-actions" />
                </Tr>
              </Thead>
              <Tbody>
                {pageRows.map((p, i) => {
                  const state = projectState(p);
                  return (
                    <Tr
                      key={p.id}
                      className={state === "failed" ? "glodrik-row-failed" : undefined}
                    >
                      <Td
                        select={{
                          rowIndex: i,
                          isSelected: selected.has(p.id),
                          isDisabled: !mayRun(p),
                          onSelect: (_e, on) => toggle(p.id, on),
                        }}
                      />
                      <Td dataLabel="Project">
                        <div className="glodrik-row-identity">
                          <span
                            className={`glodrik-row-icon ${toneClass("automation")}`}
                            aria-hidden="true"
                          >
                            {p.kind === "git" ? <GitIcon /> : <FolderIcon />}
                          </span>
                          <div className="glodrik-project-name">
                            <Link to={`/projects/${p.id}`} className="glodrik-name-link">
                              {p.name}
                            </Link>
                            <div
                              className="glodrik-muted glodrik-mono glodrik-project-source glodrik-ellipsis"
                              title={p.url ?? p.path ?? ""}
                            >
                              {p.kind === "git" ? p.url : p.path}
                            </div>
                            {p.description && (
                              <div className="glodrik-muted glodrik-small glodrik-ellipsis">
                                {p.description}
                              </div>
                            )}
                            {state === "failed" && p.sync_error && (
                              <div
                                className="glodrik-danger-text glodrik-small glodrik-ellipsis"
                                title={p.sync_error}
                              >
                                {p.sync_error}
                              </div>
                            )}
                          </div>
                        </div>
                      </Td>
                      <Td dataLabel="Branch and commit" modifier="nowrap">
                        {p.kind === "git" ? (
                          <span className="glodrik-project-revision">
                            <CodeBranchIcon aria-hidden="true" />
                            {p.branch || p.synced_branch ? (
                              <span
                                className="glodrik-chip glodrik-mono"
                                title={p.branch ? undefined : "The repository's default branch"}
                              >
                                {branchLabel(p)}
                              </span>
                            ) : (
                              <span className="glodrik-muted">default branch</span>
                            )}
                            {p.revision && (
                              <>
                                <span className="glodrik-muted" aria-hidden="true">
                                  /
                                </span>
                                <span
                                  className="glodrik-mono glodrik-muted glodrik-project-commit"
                                  title={p.revision}
                                >
                                  {shortCommit(p.revision).slice(0, 7)}
                                </span>
                              </>
                            )}
                          </span>
                        ) : (
                          <span className="glodrik-muted">–</span>
                        )}
                      </Td>
                      <Td dataLabel="Last sync" modifier="nowrap">
                        <LastSyncCell p={p} />
                      </Td>
                      <Td dataLabel="Status">
                        <StateCell p={p} />
                      </Td>
                      <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                        <RowActions
                          name={p.name}
                          main={
                            p.kind === "git" &&
                            can(p, "use") &&
                            (state === "failed"
                              ? {
                                  label: "Retry sync",
                                  icon: <RedoIcon />,
                                  onClick: () => void sync(p),
                                }
                              : {
                                  label: "Sync",
                                  icon: <SyncIcon />,
                                  onClick: () => void sync(p),
                                  disabled: state === "syncing",
                                })
                          }
                          edit={can(p, "edit") && `/projects/${p.id}/edit`}
                          more={[can(p, "edit") && { label: "Copy", onClick: () => setCopying(p) }]}
                          remove={can(p, "edit") && (() => setDeleting(p))}
                        />
                      </Td>
                    </Tr>
                  );
                })}
              </Tbody>
            </Table>
            {projects.data && !shown.length && (
              <EmptyState titleText="No project matches" headingLevel="h2" variant="sm">
                <EmptyStateBody>
                  {filtered && (
                    <Button variant="link" isInline onClick={clearFilters}>
                      Clear the filters
                    </Button>
                  )}
                </EmptyStateBody>
              </EmptyState>
            )}
          </div>
        )}
        {all.length > 0 && <TableFooter {...paging.footer} />}
      </PageSection>
      {copying && <CopyModal kind="project" item={copying} onClose={() => setCopying(null)} />}
      {deleting && (
        <DeleteProjectModal
          p={deleting}
          onClose={() => setDeleting(null)}
          onDone={() => {
            setDeleting(null);
            projects.reload();
          }}
        />
      )}
      {syncAll && (
        <SyncAllModal
          title="Projects to sync"
          items={syncAll.projects}
          skipped={syncAll.skipped}
          icon={<GitIcon className={toneClass("automation")} aria-hidden />}
          chip={branchLabel}
          start={(p) => api.post<Job>(`/projects/${p.id}/sync`, {})}
          onClose={() => setSyncAll(null)}
          onDone={(failed) => {
            setSyncAll(null);
            setSelected(new Set());
            setError(failed.length ? `Not started: ${failed.join("; ")}` : null);
            projects.reload();
          }}
        />
      )}
    </>
  );
}
