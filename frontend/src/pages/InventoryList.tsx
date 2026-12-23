// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The inventories list (mockup of 2026-11-09): host coverage and source sync activity above, the list with its
// type, sources, last sync and source status, search, filters, sync and retry, and the shared table footer.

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
import { api, can, type Inventory } from "../api";
import { ChartCard, ChartTone, categorical, Legend, ShareBar, useChartTokens } from "../charts";
import { ActivityCard } from "../components/ActivityCard";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { CopyModal } from "../components/CopyModal";
import { CreateFirst } from "../components/CreateFirst";
import { FilterSelect } from "../components/FilterSelect";
import { formatAgo, formatTime } from "../components/format";
import { SyncStatus } from "../components/ProjectStatus";
import { RowActions } from "../components/RowActions";
import { RunCommandsButton, useRunCommands } from "../components/RunCommands";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { useUrlSearch } from "../components/useUrlSearch";
import { useOrg } from "../org";
import { useInTeam, useOwners } from "../owners";
import {
  INVENTORY_STATE_LABELS,
  type InventorySyncState,
  type InventoryType,
  inventorySyncState,
  inventoryType,
  lastSyncStarted,
  sourceState,
  TYPE_LABELS,
} from "../sources";
import "./inventory-list.css";
import { LiveUpdates } from "../components/LiveUpdates";
import { LIVE_REFRESH_MS, SYNC_REFRESH_MS, useLiveRefresh } from "../components/useLiveRefresh";
import { useSort } from "../components/useSort";
import { KIND_ICONS, toneClass, tonedIcon } from "../kindIcons";

/** How many inventories the coverage bar shows by name; the rest together as "Other". */
const NAMED = 5;
const TYPE_OPTIONS = (Object.keys(TYPE_LABELS) as InventoryType[]).map((v) => ({
  value: v,
  label: TYPE_LABELS[v],
}));
const STATE_OPTIONS = (Object.keys(INVENTORY_STATE_LABELS) as InventorySyncState[]).map((v) => ({
  value: v,
  label: INVENTORY_STATE_LABELS[v],
}));

/** Starts syncs of the inventory's sources that aren't syncing (failed: only the failed ones); the errors. */
async function syncSources(inv: Inventory, failed = false): Promise<string[]> {
  const errors: string[] = [];
  for (const x of inv.sources) {
    const st = sourceState(x);
    if (st === "syncing" || (failed && st !== "failed")) continue;
    try {
      await api.post(`/inventories/${inv.id}/sources/${x.id}/sync`, {});
    } catch (err) {
      errors.push(`${inv.name} / ${x.name}: ${err instanceof Error ? err.message : String(err)}`);
    }
  }
  return errors;
}

export function InventoriesPage() {
  const { current: org } = useOrg();
  const owners = useOwners();
  const navigate = useNavigate();
  const inventories = useInTeam(
    useLoad(
      (s) =>
        org ? api.get<Inventory[]>(`/inventories?organization=${org.id}`, s) : Promise.resolve([]),
      [org?.id],
    ),
    owners,
  );
  const [search, setSearch] = useUrlSearch();
  const [ownerFilter, setOwnerFilter] = useState<string[]>([]);
  const [types, setTypes] = useState<string[]>([]);
  const [states, setStates] = useState<string[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [live, setLive] = useState(true);
  const [tick, setTick] = useState(0);
  const [deleting, setDeleting] = useState<Inventory | null>(null);
  const [copying, setCopying] = useState<Inventory | null>(null);
  const runCommands = useRunCommands();

  const all = useMemo(() => inventories.data ?? [], [inventories.data]);
  const ownerOptions = useMemo(
    () =>
      [...new Set(all.map((i) => owners.ownerLabel(i)))]
        .sort()
        .map((o) => ({ value: o, label: o })),
    [all, owners],
  );
  const q = search.trim().toLowerCase();
  const shown = all.filter(
    (i) =>
      (!q ||
        [i.name, i.description, ...i.sources.map((x) => x.name)].some((x) =>
          x.toLowerCase().includes(q),
        )) &&
      (!ownerFilter.length || ownerFilter.includes(owners.ownerLabel(i))) &&
      (!types.length || types.includes(inventoryType(i))) &&
      (!states.length || states.includes(inventorySyncState(i))),
  );
  const { sorted, th } = useSort(
    shown,
    {
      name: (i) => i.name,
      type: (i) => TYPE_LABELS[inventoryType(i)],
      hosts: (i) => i.host_count,
      groups: (i) => i.group_count,
      sources: (i) => i.sources.map((x) => x.name).join(", "),
      last: (i) => {
        const at = lastSyncStarted(i);
        return at ? -new Date(at).getTime() : null;
      },
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, JSON.stringify([search, ownerFilter, types, states]));
  const rows = paging.shown;
  const mayCreate =
    owners.teams.some((t) => can(t, "edit")) || owners.organizations.some((o) => can(o, "edit"));
  const filtered = !!(q || ownerFilter.length || types.length || states.length);
  const clearFilters = () => {
    setSearch("");
    setOwnerFilter([]);
    setTypes([]);
    setStates([]);
  };
  const maySync = (i: Inventory) => can(i, "use") && i.sources.length > 0;
  const mayRun = (i: Inventory) => !runCommands.problem([i]);
  const maySelect = (i: Inventory) => maySync(i) || mayRun(i);
  const chosen = all.filter((i) => selected.has(i.id) && maySync(i));
  // Run commands on the selected: a job on each.
  const chosenRun = all.filter((i) => selected.has(i.id) && mayRun(i));
  const selectable = rows.filter(maySelect);
  const allSelected = selectable.length > 0 && selectable.every((i) => selected.has(i.id));
  const toggle = (id: string, on: boolean) =>
    setSelected((cur) => {
      const next = new Set(cur);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });

  // While a source syncs: its progress, until it's done.
  const syncing = all.some((i) => inventorySyncState(i) === "syncing");
  const interval = syncing ? SYNC_REFRESH_MS : LIVE_REFRESH_MS;
  const { reload } = inventories;
  useLiveRefresh(live, interval, () => {
    reload();
    setTick((n) => n + 1);
  });

  async function sync(invs: Inventory[], failed = false) {
    setError(null);
    setBusy(true);
    const errors = (await Promise.all(invs.map((i) => syncSources(i, failed)))).flat();
    setBusy(false);
    setError(errors.length ? `Not started: ${errors.join("; ")}` : null);
    reload();
    setTick((n) => n + 1);
  }

  useListKeys({
    table: "table.glodrik-inventories",
    search: "input[aria-label='Find an inventory']",
    onNew: mayCreate ? () => navigate("/inventories/new") : undefined,
    actions: {
      e: (i) => {
        const inv = rows[i];
        if (inv && can(inv, "edit")) navigate(`/inventories/${inv.id}/edit`);
      },
      s: (i) => {
        const inv = rows[i];
        if (inv && maySync(inv)) void sync([inv]);
      },
      x: (i) => {
        const inv = rows[i];
        if (inv && maySelect(inv)) toggle(inv.id, !selected.has(inv.id));
      },
    },
    help: [
      { keys: ["s"], label: "Sync its sources" },
      { keys: ["x"], label: "Select the inventory" },
      { keys: ["e"], label: "Edit the inventory" },
      ...(mayCreate ? [{ keys: ["n"], label: "New inventory" }] : []),
    ],
  });

  return (
    <>
      <PageSection>
        <Flex
          justifyContent={{ default: "justifyContentSpaceBetween" }}
          alignItems={{ default: "alignItemsFlexStart" }}
          flexWrap={{ default: "wrap" }}
        >
          <div>
            <Title headingLevel="h1">Inventories</Title>
            <p className="glodrik-muted">The hosts and groups your automation targets.</p>
          </div>
          <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}>
            <LiveUpdates active={live} interval={interval} onToggle={() => setLive((on) => !on)} />
            {mayCreate && (
              <Button icon={<PlusIcon />} onClick={() => navigate("/inventories/new")}>
                New inventory
              </Button>
            )}
          </Flex>
        </Flex>
        {all.length > 0 && (
          <ChartTone tone="infra">
            <div className="glodrik-stats-row glodrik-stats-row-two glodrik-inventory-charts">
              <Coverage inventories={shown} />
              <ActivityCard
                title="Source sync activity"
                path="/inventories/sync-activity"
                orgId={org?.id}
                refresh={syncing ? "syncing" : tick}
                only={shown.map((i) => i.id)}
                groupBy="inventory"
              />
            </div>
          </ChartTone>
        )}
      </PageSection>
      <PageSection isFilled>
        {(inventories.error || error) && (
          <Alert
            variant="danger"
            isInline
            title={inventories.error ?? error}
            className="pf-v6-u-mb-md"
          />
        )}
        {inventories.data && !all.length ? (
          <EmptyState
            titleText="No inventories yet"
            headingLevel="h2"
            icon={tonedIcon("inventory")}
          >
            {mayCreate && <CreateFirst what="inventory" />}
          </EmptyState>
        ) : (
          <div className="glodrik-panel">
            <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput
                    aria-label="Find an inventory"
                    placeholder="Find an inventory…"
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
                    category="Source status"
                    options={STATE_OPTIONS}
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
                      isDisabled={busy}
                      onClick={() => {
                        void sync(chosen);
                        setSelected(new Set());
                      }}
                    >
                      Sync {chosen.length} selected
                    </Button>
                  </ToolbarItem>
                )}
                <ToolbarItem>
                  <RunCommandsButton
                    inventories={chosenRun}
                    runCommands={runCommands}
                    selected={chosenRun.length}
                  />
                </ToolbarItem>
              </ToolbarContent>
            </Toolbar>
            <Table
              aria-label="Inventories"
              className="glodrik-inventories glodrik-fixed-table glodrik-stacked-actions"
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
                        for (const i of selectable) toggle(i.id, on);
                      },
                    }}
                  />
                  <Th sort={th("name")}>Inventory</Th>
                  <Th sort={th("type")} className="glodrik-col-type">
                    Type
                  </Th>
                  <Th sort={th("hosts")} className="glodrik-number glodrik-col-count">
                    Hosts
                  </Th>
                  <Th sort={th("groups")} className="glodrik-number glodrik-col-count">
                    Groups
                  </Th>
                  <Th sort={th("sources")} className="glodrik-col-sources">
                    Sources
                  </Th>
                  <Th sort={th("last")} className="glodrik-col-last-sync">
                    Last sync
                  </Th>
                  <Th screenReaderText="Actions" className="glodrik-col-actions" />
                </Tr>
              </Thead>
              <Tbody>
                {rows.map((inv, n) => {
                  const state = inventorySyncState(inv);
                  const failed = inv.sources.find((x) => sourceState(x) === "failed");
                  const last = lastSyncStarted(inv);
                  return (
                    <Tr
                      key={inv.id}
                      className={state === "failed" ? "glodrik-row-failed" : undefined}
                    >
                      <Td
                        select={{
                          rowIndex: n,
                          isSelected: selected.has(inv.id),
                          isDisabled: !maySelect(inv),
                          onSelect: (_e, on) => toggle(inv.id, on),
                        }}
                      />
                      <Td dataLabel="Inventory">
                        <div className="glodrik-row-identity">
                          <KIND_ICONS.inventory
                            className={`glodrik-row-icon ${toneClass("infra")}`}
                            aria-hidden
                          />
                          <div className="glodrik-inventory-name">
                            <Link to={`/inventories/${inv.id}`} className="glodrik-name-link">
                              {inv.name}
                            </Link>
                            <div className="glodrik-muted glodrik-ellipsis">
                              {owners.ownerLabel(inv)}
                            </div>
                            {inv.description && (
                              <div className="glodrik-muted glodrik-small glodrik-ellipsis">
                                {inv.description}
                              </div>
                            )}
                            {failed?.sync_error && (
                              <div
                                className="glodrik-danger-text glodrik-small glodrik-ellipsis"
                                title={failed.sync_error}
                              >
                                {failed.name}: {failed.sync_error}
                              </div>
                            )}
                          </div>
                        </div>
                      </Td>
                      <Td dataLabel="Type">
                        <span className="glodrik-tag">{TYPE_LABELS[inventoryType(inv)]}</span>
                      </Td>
                      <Td dataLabel="Hosts" className="glodrik-number">
                        <Link
                          to={`/inventories/${inv.id}?tab=hosts`}
                          aria-label={`${inv.host_count} hosts of ${inv.name}`}
                        >
                          {inv.host_count}
                        </Link>
                        {inv.disabled_host_count > 0 && (
                          <div className="glodrik-muted">{inv.disabled_host_count} disabled</div>
                        )}
                      </Td>
                      <Td dataLabel="Groups" className="glodrik-number">
                        {inv.group_count}
                      </Td>
                      <Td dataLabel="Sources">
                        {/* Their state, and below it the sources by name; both open the inventory's sources. */}
                        {state === "none" ? (
                          <SyncStatus state="local" label={INVENTORY_STATE_LABELS.none} compact />
                        ) : (
                          <Link
                            to={`/inventories/${inv.id}?tab=sources`}
                            className="glodrik-project-status-link"
                          >
                            <SyncStatus
                              state={state}
                              label={INVENTORY_STATE_LABELS[state]}
                              compact
                            />
                          </Link>
                        )}
                        {inv.sources.length > 0 && (
                          <Link
                            to={`/inventories/${inv.id}?tab=sources`}
                            className="glodrik-tags glodrik-inventory-sources"
                            aria-label={`Sources of ${inv.name}`}
                          >
                            {inv.sources.map((x) => (
                              <span key={x.id} className="glodrik-tag glodrik-mono">
                                {x.name}
                              </span>
                            ))}
                          </Link>
                        )}
                      </Td>
                      <Td dataLabel="Last sync" modifier="nowrap">
                        {last ? (
                          <Tooltip content={`Started ${formatTime(last)}`}>
                            <span tabIndex={0}>{formatAgo(last)}</span>
                          </Tooltip>
                        ) : (
                          <span className="glodrik-muted">–</span>
                        )}
                      </Td>
                      <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                        <RowActions
                          name={inv.name}
                          main={[
                            ...(maySync(inv)
                              ? [
                                  state === "failed"
                                    ? {
                                        label: "Retry sync",
                                        icon: <RedoIcon />,
                                        onClick: () => void sync([inv], true),
                                        disabled: busy,
                                      }
                                    : {
                                        label: "Sync",
                                        icon: <SyncIcon />,
                                        onClick: () => void sync([inv]),
                                        disabled: busy || state === "syncing",
                                      },
                                ]
                              : []),
                            runCommands.rowAction(inv),
                          ]}
                          edit={can(inv, "edit") && `/inventories/${inv.id}/edit`}
                          more={[
                            can(inv, "edit") && { label: "Copy", onClick: () => setCopying(inv) },
                          ]}
                          remove={can(inv, "edit") && (() => setDeleting(inv))}
                        />
                      </Td>
                    </Tr>
                  );
                })}
              </Tbody>
            </Table>
            {inventories.data && !shown.length && (
              <EmptyState titleText="No inventory matches" headingLevel="h2" variant="sm">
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
      {copying && <CopyModal kind="inventory" item={copying} onClose={() => setCopying(null)} />}
      {runCommands.dialog}
      {deleting && (
        <DeleteInventoryModal
          inventory={deleting}
          onClose={() => setDeleting(null)}
          onDone={() => inventories.reload()}
        />
      )}
    </>
  );
}

/** Deleting an inventory, from its list or its page (the dialog blueprint): the inventory as the bordered list. */
export function DeleteInventoryModal({
  inventory: inv,
  onClose,
  onDone,
}: {
  inventory: Inventory;
  onClose: () => void;
  onDone: () => void;
}) {
  return (
    <ConfirmModal
      title="Delete inventory?"
      confirm="Delete inventory"
      icon={<TrashIcon />}
      action={() => api.delete(`/inventories/${inv.id}`)}
      onClose={onClose}
      onDone={() => {
        onClose();
        onDone();
      }}
    >
      <DialogObject kind="inventory" label="Inventory" name={inv.name} />
      <p>
        Its {inv.host_count} host{inv.host_count === 1 ? "" : "s"} and {inv.group_count} group
        {inv.group_count === 1 ? "" : "s"} are deleted with it; past jobs keep their results. While
        templates use it, it can't be deleted.
      </p>
    </ConfirmModal>
  );
}

/** Host entries per inventory as one bar: the largest by name, the rest as "Other"; a part opens its inventory. */
function Coverage({ inventories }: { inventories: Inventory[] }) {
  const t = useChartTokens();
  const navigate = useNavigate();
  const total = inventories.reduce((n, i) => n + i.host_count, 0);
  const parts = useMemo(() => {
    // The infrastructure colour first, as the page's other charts (ChartTone).
    const colors = [...new Set([t.infra, ...categorical(t)])].filter((c) => c !== t.neutral);
    const sorted = [...inventories]
      .filter((i) => i.host_count > 0)
      .sort((a, b) => b.host_count - a.host_count);
    const named = sorted.slice(0, NAMED).map((i, n) => ({
      key: i.id,
      label: i.name,
      color: colors[n % colors.length]!,
      value: i.host_count,
    }));
    const rest = sorted.slice(NAMED).reduce((n, i) => n + i.host_count, 0);
    return rest
      ? [
          ...named,
          {
            key: "other",
            label: `Other (${sorted.length - NAMED})`,
            color: t.neutral,
            value: rest,
          },
        ]
      : named;
  }, [inventories, t]);
  const open = (key: string) => {
    if (key !== "other") navigate(`/inventories/${key}`);
  };
  return (
    <ChartCard
      title="Inventory coverage"
      subtitle={
        <>
          {total} host entr{total === 1 ? "y" : "ies"} across {inventories.length} inventor
          {inventories.length === 1 ? "y" : "ies"}
        </>
      }
    >
      <div className="glodrik-share">
        <ShareBar parts={parts} label="Host entries per inventory" onPartClick={open} />
        {parts.length > 0 ? (
          <Legend
            direction="row"
            label="Host entries per inventory"
            items={parts.map((p) => ({ ...p, value: p.value }))}
          />
        ) : (
          <span className="glodrik-muted glodrik-small">No hosts yet.</span>
        )}
      </div>
    </ChartCard>
  );
}
