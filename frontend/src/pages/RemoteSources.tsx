// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The Library's remote sources (docs: design/library.md#remote-sources-and-syncing): the Galaxy servers and git
// repositories content is synced from, laid out as the projects list (ProjectList.tsx): their states and sync
// activity, the list with their type (as the inventories list's), what they sync and their last sync; each opens its page (RemoteSource.tsx), the form is a page of its own
// (RemoteSourceForm.tsx).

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
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import RedoIcon from "@patternfly/react-icons/dist/esm/icons/redo-icon";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api, can, type Job, type RemoteSource } from "../api";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { CreateFirst } from "../components/CreateFirst";
import { FilterSelect } from "../components/FilterSelect";
import { formatAgo, formatTime } from "../components/format";
import { LiveUpdates } from "../components/LiveUpdates";
import { SyncStateCell } from "../components/ProjectStatus";
import { RowActions } from "../components/RowActions";
import { SyncAllModal } from "../components/SyncAllModal";
import { SyncCharts } from "../components/SyncCharts";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { LIVE_REFRESH_MS, SYNC_REFRESH_MS, useLiveRefresh } from "../components/useLiveRefresh";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { useUrlSearch } from "../components/useUrlSearch";
import { KIND_ICONS, KIND_TONES, toneClass, tonedIcon } from "../kindIcons";
import { REMOTE_KINDS, remoteSourceState, remoteWhere, syncsText } from "../library";
import { useOrg } from "../org";
import { useInTeam, useOwners } from "../owners";
import { type ProjectState, STATE_LABELS } from "../projects";
import "./project-list.css";

const SrcIcon = KIND_ICONS.remote_source;
export const syncing = (r: RemoteSource) =>
  r.sync_status === "pending" || r.sync_status === "waiting" || r.sync_status === "running";

const TYPE_OPTIONS = (Object.keys(REMOTE_KINDS) as RemoteSource["kind"][]).map((v) => ({
  value: v,
  label: REMOTE_KINDS[v],
}));

/** The status column's order, as the projects list's: what needs a look first. */
const STATE_ORDER: ProjectState[] = ["failed", "syncing", "never", "synced"];

/** May the user sync it now: theirs to use, something to sync, not syncing. */
const mayRun = (r: RemoteSource) =>
  can(r, "use") && !syncing(r) && (r.collections.length > 0 || r.roles.length > 0);

/** Starts a source's sync; the job's page shows it. */
export async function syncNow(r: RemoteSource): Promise<Job> {
  return api.post<Job>(`/remote-sources/${r.id}/sync`, {});
}

export function RemoteSourcesPage() {
  const { current: org } = useOrg();
  const owners = useOwners();
  const navigate = useNavigate();
  const list = useInTeam(
    useLoad(
      (s) =>
        org
          ? api.get<RemoteSource[]>(`/remote-sources?organization=${org.id}`, s)
          : Promise.resolve([]),
      [org?.id],
    ),
    owners,
  );
  const [live, setLive] = useState(true);
  const [tick, setTick] = useState(0);
  const [syncAll, setSyncAll] = useState<{ sources: RemoteSource[]; skipped: number } | null>(null);
  const [deleting, setDeleting] = useState<RemoteSource | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useUrlSearch();
  const [states, setStates] = useState<string[]>([]);
  const [ownerFilter, setOwnerFilter] = useState<string[]>([]);
  const [types, setTypes] = useState<string[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  const all = useMemo(() => list.data ?? [], [list.data]);
  const busy = all.some(syncing);
  useLiveRefresh(live, busy ? SYNC_REFRESH_MS : LIVE_REFRESH_MS, () => {
    list.reload();
    setTick((n) => n + 1);
  });
  const ownerOptions = useMemo(
    () =>
      [...new Set(all.map((r) => owners.ownerLabel(r)))]
        .sort()
        .map((o) => ({ value: o, label: o })),
    [all, owners],
  );

  const q = search.trim().toLowerCase();
  // As the projects list: the charts count what all the filters leave, the status filter's choices without it.
  const matching = all.filter(
    (r) =>
      (!q ||
        [
          r.name,
          r.server_url,
          r.description,
          ...r.collections.map((c) => c.name),
          ...r.roles.map((x) => x.name),
        ].some((v) => v.toLowerCase().includes(q))) &&
      (!types.length || types.includes(r.kind)) &&
      (!ownerFilter.length || ownerFilter.includes(owners.ownerLabel(r))),
  );
  const shown = matching.filter((r) => !states.length || states.includes(remoteSourceState(r)));
  const countOf = (rows: RemoteSource[]) => {
    const c: Record<ProjectState, number> = {
      synced: 0,
      syncing: 0,
      failed: 0,
      never: 0,
      local: 0,
    };
    for (const r of rows) c[remoteSourceState(r)] += 1;
    return c;
  };
  const shownCounts = countOf(shown);
  const stateOptions = (["synced", "syncing", "failed", "never"] as ProjectState[]).map((s) => ({
    value: s,
    label: STATE_LABELS[s],
  }));
  const { sorted, th } = useSort(
    shown,
    {
      name: (r) => r.name,
      type: (r) => REMOTE_KINDS[r.kind],
      syncs: (r) => r.collections.length + r.roles.length,
      last: (r) => {
        const at = r.sync_started_at ?? r.synced_at;
        return at ? -Date.parse(at) : null;
      },
      status: (r) => STATE_ORDER.indexOf(remoteSourceState(r)),
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, JSON.stringify([search, states, types, ownerFilter]));
  const rows = paging.shown;
  const selectable = rows.filter(mayRun);
  const chosen = all.filter((r) => selected.has(r.id) && mayRun(r));
  const allSelected = selectable.length > 0 && selectable.every((r) => selected.has(r.id));
  const mayCreate =
    owners.teams.some((t) => can(t, "edit")) || owners.organizations.some((o) => can(o, "edit"));
  const filtered = !!(q || states.length || types.length || ownerFilter.length);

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
    setTypes([]);
    setOwnerFilter([]);
  }
  async function sync(r: RemoteSource) {
    setError(null);
    try {
      await syncNow(r);
      list.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  useListKeys({
    table: "table.glodrik-remote-sources",
    search: "input[aria-label='Find a remote source']",
    onNew: mayCreate ? () => navigate("/library/remote-sources/new") : undefined,
    actions: {
      s: (i) => {
        const r = rows[i];
        if (r && mayRun(r)) void sync(r);
      },
      x: (i) => {
        const r = rows[i];
        if (r && mayRun(r)) toggle(r.id, !selected.has(r.id));
      },
      e: (i) => {
        const r = rows[i];
        if (r && can(r, "edit")) navigate(`/library/remote-sources/${r.id}/edit`);
      },
    },
    help: [
      { keys: ["s"], label: "Sync the source" },
      { keys: ["x"], label: "Select or unselect the source" },
      { keys: ["e"], label: "Edit the source" },
      ...(mayCreate ? [{ keys: ["n"], label: "New remote source" }] : []),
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
            <Title headingLevel="h1">Remote sources</Title>
            <p className="glodrik-muted">
              Galaxy servers and git repositories the Library copies collections and roles from.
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
                    sources: all.filter(mayRun),
                    skipped: all.filter((r) => !mayRun(r)).length,
                  })
                }
              >
                Sync all
              </Button>
            )}
            {mayCreate && (
              <Button icon={<PlusIcon />} onClick={() => navigate("/library/remote-sources/new")}>
                New remote source
              </Button>
            )}
          </Flex>
        </Flex>
        {all.length > 0 && (
          <SyncCharts
            title="Remote source status"
            label="Remote sources"
            activity="/remote-sources/sync-activity"
            groupBy="source"
            counts={shownCounts}
            only={shown.map((r) => r.id)}
            states={states}
            orgId={org?.id}
            refresh={busy ? "syncing" : tick}
            onState={(st) => setStates(states.length === 1 && states[0] === st ? [] : [st])}
          />
        )}
      </PageSection>
      <PageSection isFilled>
        {(list.error || error) && (
          <Alert variant="danger" isInline title={list.error ?? error} className="pf-v6-u-mb-md" />
        )}
        {list.data && !all.length ? (
          <EmptyState
            titleText="No remote sources yet"
            headingLevel="h2"
            icon={tonedIcon("remote_source")}
          >
            {mayCreate && <CreateFirst what="remote source" />}
          </EmptyState>
        ) : (
          <div className="glodrik-panel">
            <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput
                    aria-label="Find a remote source"
                    placeholder="Find by name, URL or collection"
                    value={search}
                    onChange={(_e, v) => setSearch(v)}
                    onClear={() => setSearch("")}
                    style={{ minWidth: "18rem" }}
                  />
                </ToolbarItem>
                <ToolbarGroup variant="filter-group">
                  <FilterSelect
                    category="Type"
                    options={TYPE_OPTIONS}
                    chosen={types}
                    onChange={setTypes}
                  />
                  <FilterSelect
                    category="Status"
                    options={stateOptions}
                    chosen={states}
                    onChange={setStates}
                  />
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
                      onClick={() => setSyncAll({ sources: chosen, skipped: 0 })}
                    >
                      Sync {chosen.length} selected
                    </Button>
                  </ToolbarItem>
                )}
              </ToolbarContent>
            </Toolbar>
            <Table
              aria-label="Remote sources"
              className="glodrik-remote-sources glodrik-fixed-table glodrik-stacked-actions"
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
                        for (const r of selectable) toggle(r.id, on);
                      },
                    }}
                  />
                  <Th sort={th("name")}>Remote source</Th>
                  <Th sort={th("type")} className="glodrik-col-type">
                    Type
                  </Th>
                  <Th sort={th("syncs")} className="glodrik-col-revision">
                    Syncs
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
                {rows.map((r, i) => {
                  const state = remoteSourceState(r);
                  return (
                    <Tr
                      key={r.id}
                      className={state === "failed" ? "glodrik-row-failed" : undefined}
                    >
                      <Td
                        select={{
                          rowIndex: i,
                          isSelected: selected.has(r.id),
                          isDisabled: !mayRun(r),
                          onSelect: (_e, on) => toggle(r.id, on),
                        }}
                      />
                      <Td dataLabel="Remote source">
                        <div className="glodrik-row-identity">
                          <span
                            className={`glodrik-row-icon ${toneClass(KIND_TONES.remote_source)}`}
                            aria-hidden="true"
                          >
                            <SrcIcon />
                          </span>
                          <div className="glodrik-project-name">
                            <Link
                              to={`/library/remote-sources/${r.id}`}
                              className="glodrik-name-link"
                            >
                              {r.name}
                            </Link>
                            <div
                              className="glodrik-muted glodrik-mono glodrik-project-source glodrik-ellipsis"
                              title={remoteWhere(r)}
                            >
                              {remoteWhere(r)}
                            </div>
                            {r.description && (
                              <div className="glodrik-muted glodrik-small glodrik-ellipsis">
                                {r.description}
                              </div>
                            )}
                            {state === "failed" && r.sync_error && (
                              <div
                                className="glodrik-danger-text glodrik-small glodrik-ellipsis"
                                title={r.sync_error}
                              >
                                {r.sync_error}
                              </div>
                            )}
                          </div>
                        </div>
                      </Td>
                      <Td dataLabel="Type">
                        <span className="glodrik-tag">{REMOTE_KINDS[r.kind]}</span>
                      </Td>
                      <Td dataLabel="Syncs" modifier="nowrap">
                        {syncsText(r)}
                      </Td>
                      <Td dataLabel="Last sync" modifier="nowrap">
                        <LastSyncCell r={r} />
                      </Td>
                      <Td dataLabel="Status">
                        <SyncStateCell state={state} p={r} />
                      </Td>
                      <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                        <RowActions
                          name={r.name}
                          main={
                            can(r, "use") &&
                            (state === "failed"
                              ? {
                                  label: "Retry sync",
                                  icon: <RedoIcon />,
                                  onClick: () => void sync(r),
                                }
                              : {
                                  label: "Sync",
                                  icon: <SyncIcon />,
                                  onClick: () => void sync(r),
                                  disabled: !mayRun(r),
                                })
                          }
                          edit={can(r, "edit") && `/library/remote-sources/${r.id}/edit`}
                          remove={can(r, "edit") && (() => setDeleting(r))}
                        />
                      </Td>
                    </Tr>
                  );
                })}
              </Tbody>
            </Table>
            {list.data && !shown.length && (
              <EmptyState titleText="No remote source matches" headingLevel="h2" variant="sm">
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
      {deleting && (
        <DeleteRemoteSourceModal
          source={deleting}
          onClose={() => setDeleting(null)}
          onDone={list.reload}
        />
      )}
      {syncAll && (
        <SyncAllModal
          title="Remote sources to sync"
          items={syncAll.sources}
          skipped={syncAll.skipped}
          icon={<SrcIcon className={toneClass(KIND_TONES.remote_source)} aria-hidden />}
          start={syncNow}
          onClose={() => setSyncAll(null)}
          onDone={(failed) => {
            setSyncAll(null);
            setSelected(new Set());
            setError(failed.length ? `Not started: ${failed.join("; ")}` : null);
            list.reload();
          }}
        />
      )}
    </>
  );
}

/** When the latest sync started, whatever came of it (its result is the status column), as the projects list's. */
function LastSyncCell({ r }: { r: RemoteSource }) {
  const time = r.sync_started_at ?? r.synced_at;
  return time ? (
    <Tooltip content={`Started ${formatTime(time)}`}>
      <span tabIndex={0}>{formatAgo(time)}</span>
    </Tooltip>
  ) : (
    <span className="glodrik-muted">–</span>
  );
}

export function RemoteSyncTime({ at }: { at: string }) {
  return (
    <Tooltip content={formatTime(at)}>
      <span tabIndex={0} className="glodrik-muted">
        {formatAgo(at)}
      </span>
    </Tooltip>
  );
}

export function DeleteRemoteSourceModal({
  source,
  onClose,
  onDone,
}: {
  source: RemoteSource;
  onClose: () => void;
  onDone: () => void;
}) {
  return (
    <ConfirmModal
      title="Delete remote source?"
      confirm="Delete remote source"
      icon={<TrashIcon />}
      action={() => api.delete(`/remote-sources/${source.id}`)}
      onClose={onClose}
      onDone={() => {
        onClose();
        onDone();
      }}
    >
      <DialogObject
        kind="remote_source"
        label="Remote source"
        name={source.name}
        detail={<span className="glodrik-mono">{remoteWhere(source)}</span>}
      />
      <p>What it synced stays in the Library.</p>
    </ConfirmModal>
  );
}
