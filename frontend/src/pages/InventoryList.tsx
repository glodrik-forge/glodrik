// The inventories list (mockup of 2026-11-09): host coverage and source sync activity above, the list with its
// type, sources, last sync and source status, search, filters, sync and retry, and the shared table footer.
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import {
  Alert, Button, Dropdown, DropdownItem, DropdownList, Divider, EmptyState, EmptyStateBody, Flex, MenuToggle,
  PageSection, SearchInput, Title, Toolbar, ToolbarContent, ToolbarGroup, ToolbarItem, Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import EllipsisHIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-h-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import RedoIcon from "@patternfly/react-icons/dist/esm/icons/redo-icon";
import ServerIcon from "@patternfly/react-icons/dist/esm/icons/server-icon";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import { api, can, type Inventory } from "../api";
import { categorical, ChartCard, Legend, ShareBar, useChartTokens } from "../charts";
import { AccessModal } from "../components/Access";
import { ConfirmModal } from "../components/ConfirmModal";
import { FilterSelect } from "../components/FilterSelect";
import { SyncStatus } from "../components/ProjectStatus";
import { SyncActivity } from "../components/SyncActivity";
import { formatAgo, formatTime } from "../components/format";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { useOrg } from "../org";
import { useOwners, type Owners } from "../owners";
import {
  INVENTORY_STATE_LABELS, inventorySyncState, inventoryType, lastSyncStarted, sourceState, TYPE_LABELS,
  type InventorySyncState, type InventoryType,
} from "../sources";
import "./inventory-list.css";

/** How many inventories the coverage bar shows by name; the rest together as "Other". */
const NAMED = 5;
const REFRESH_MS = 2000;
const TYPE_OPTIONS = (Object.keys(TYPE_LABELS) as InventoryType[]).map((v) => ({ value: v, label: TYPE_LABELS[v] }));
const STATE_OPTIONS = (Object.keys(INVENTORY_STATE_LABELS) as InventorySyncState[])
  .map((v) => ({ value: v, label: INVENTORY_STATE_LABELS[v] }));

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
  const inventories = useLoad((s) => (org ? api.get<Inventory[]>(`/inventories?organization=${org.id}`, s)
    : Promise.resolve([])), [org?.id]);
  const [search, setSearch] = useState("");
  const [ownerFilter, setOwnerFilter] = useState<string[]>([]);
  const [types, setTypes] = useState<string[]>([]);
  const [states, setStates] = useState<string[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [access, setAccess] = useState<Inventory | null>(null);
  const [deleting, setDeleting] = useState<Inventory | null>(null);

  const all = useMemo(() => inventories.data ?? [], [inventories.data]);
  const ownerOptions = useMemo(() => [...new Set(all.map((i) => owners.ownerLabel(i)))].sort()
    .map((o) => ({ value: o, label: o })), [all, owners]);
  const q = search.trim().toLowerCase();
  const shown = all.filter((i) => (!q || [i.name, i.description, ...i.sources.map((x) => x.name)]
    .some((x) => x.toLowerCase().includes(q)))
    && (!ownerFilter.length || ownerFilter.includes(owners.ownerLabel(i)))
    && (!types.length || types.includes(inventoryType(i)))
    && (!states.length || states.includes(inventorySyncState(i))));
  const paging = usePaging(shown, JSON.stringify([search, ownerFilter, types, states]));
  const rows = paging.shown;
  const mayCreate = owners.teams.some((t) => can(t, "edit")) || owners.organizations.some((o) => can(o, "edit"));
  const filtered = !!(q || ownerFilter.length || types.length || states.length);
  const clearFilters = () => { setSearch(""); setOwnerFilter([]); setTypes([]); setStates([]); };
  const maySync = (i: Inventory) => can(i, "use") && i.sources.length > 0;
  const chosen = all.filter((i) => selected.has(i.id) && maySync(i));
  const selectable = rows.filter(maySync);
  const allSelected = selectable.length > 0 && selectable.every((i) => selected.has(i.id));
  const toggle = (id: string, on: boolean) => setSelected((cur) => {
    const next = new Set(cur);
    if (on) next.add(id); else next.delete(id);
    return next;
  });

  // While a source syncs: its progress, until it's done.
  const syncing = all.some((i) => inventorySyncState(i) === "syncing");
  const { reload } = inventories;
  useEffect(() => {
    if (!syncing) return;
    const t = setInterval(reload, REFRESH_MS);
    return () => clearInterval(t);
  }, [syncing, reload]);

  async function sync(invs: Inventory[], failed = false) {
    setError(null);
    setBusy(true);
    const errors = (await Promise.all(invs.map((i) => syncSources(i, failed)))).flat();
    setBusy(false);
    setError(errors.length ? `Not started: ${errors.join("; ")}` : null);
    reload();
  }

  const keysHelp = useListKeys({
    table: "table.glodrik-inventories", search: "input[aria-label='Find an inventory']",
    onNew: mayCreate ? () => navigate("/inventories/new") : undefined,
    actions: {
      e: (i) => { const inv = rows[i]; if (inv && can(inv, "edit")) navigate(`/inventories/${inv.id}/edit`); },
      s: (i) => { const inv = rows[i]; if (inv && maySync(inv)) void sync([inv]); },
      x: (i) => { const inv = rows[i]; if (inv && maySync(inv)) toggle(inv.id, !selected.has(inv.id)); },
    },
    help: [{ keys: ["s"], label: "Sync its sources" }, { keys: ["x"], label: "Select the inventory" },
      { keys: ["e"], label: "Edit the inventory" }, ...(mayCreate ? [{ keys: ["n"], label: "New inventory" }] : [])],
  });

  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}>
          <div>
            <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapSm" }}>
              <Title headingLevel="h1">Inventories</Title>
              {inventories.data && <span className="glodrik-count-chip" aria-label={`${all.length} inventories`}>{all.length}</span>}
            </Flex>
            <p className="glodrik-muted">The hosts and groups your automation targets.</p>
          </div>
          {mayCreate && <Button icon={<PlusIcon />} onClick={() => navigate("/inventories/new")}>New inventory</Button>}
        </Flex>
        {all.length > 0 && (
          <div className="glodrik-stats-row glodrik-stats-row-two glodrik-inventory-charts">
            <Coverage inventories={all} />
            {/* Again once running syncs are done. */}
            <SyncActivity title="Source sync activity" path="/inventories/sync-activity" orgId={org?.id} refresh={syncing} />
          </div>
        )}
      </PageSection>
      <PageSection isFilled>
        {(inventories.error || error) && <Alert variant="danger" isInline title={inventories.error ?? error} className="pf-v6-u-mb-md" />}
        {inventories.data && !all.length ? (
          <EmptyState titleText="No inventories yet" headingLevel="h2" icon={ServerIcon}>
            <EmptyStateBody>An inventory holds the hosts and groups templates run against.</EmptyStateBody>
            {mayCreate && <Button onClick={() => navigate("/inventories/new")}>New inventory</Button>}
          </EmptyState>
        ) : (
          <div className="glodrik-panel">
            <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput aria-label="Find an inventory" placeholder="Find an inventory…" value={search}
                    onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} style={{ minWidth: "18rem" }} />
                </ToolbarItem>
                <ToolbarGroup variant="filter-group">
                  <FilterSelect category="Type" options={TYPE_OPTIONS} chosen={types} onChange={setTypes} />
                  <FilterSelect category="Source status" options={STATE_OPTIONS} chosen={states} onChange={setStates} />
                  {ownerOptions.length > 1 && (
                    <FilterSelect category="Owner" options={ownerOptions} chosen={ownerFilter} onChange={setOwnerFilter} />
                  )}
                </ToolbarGroup>
                {chosen.length > 0 && (
                  <ToolbarItem>
                    <Button variant="secondary" icon={<SyncIcon />} isDisabled={busy}
                      onClick={() => { void sync(chosen); setSelected(new Set()); }}>
                      Sync {chosen.length} selected
                    </Button>
                  </ToolbarItem>
                )}
              </ToolbarContent>
            </Toolbar>
            <Table aria-label="Inventories" className="glodrik-inventories">
              <Thead>
                <Tr>
                  <Th screenReaderText="Select" select={{
                    isSelected: allSelected, isHeaderSelectDisabled: !selectable.length,
                    onSelect: (_e, on) => selectable.forEach((i) => toggle(i.id, on)),
                  }} />
                  <Th>Inventory</Th>
                  <Th modifier="nowrap">Type</Th>
                  <Th modifier="nowrap" className="glodrik-number">Hosts</Th>
                  <Th modifier="nowrap" className="glodrik-number">Groups</Th>
                  <Th>Sources</Th>
                  <Th modifier="nowrap">Last sync</Th>
                  <Th modifier="nowrap">Source status</Th>
                  <Th modifier="nowrap">Owner</Th>
                  <Th screenReaderText="Actions" />
                </Tr>
              </Thead>
              <Tbody>
                {rows.map((inv, n) => {
                  const state = inventorySyncState(inv);
                  const failed = inv.sources.find((x) => sourceState(x) === "failed");
                  const last = lastSyncStarted(inv);
                  return (
                    <Tr key={inv.id} className={state === "failed" ? "glodrik-row-failed" : undefined}>
                      <Td select={{ rowIndex: n, isSelected: selected.has(inv.id), isDisabled: !maySync(inv),
                        onSelect: (_e, on) => toggle(inv.id, on) }} />
                      <Td dataLabel="Inventory">
                        <div className="glodrik-inventory-name">
                          <Link to={`/inventories/${inv.id}`} className="glodrik-strong">{inv.name}</Link>
                          {inv.description && <div className="glodrik-muted glodrik-small glodrik-ellipsis">{inv.description}</div>}
                          {failed?.sync_error && (
                            <div className="glodrik-danger-text glodrik-small glodrik-ellipsis" title={failed.sync_error}>
                              {failed.name}: {failed.sync_error}
                            </div>
                          )}
                        </div>
                      </Td>
                      <Td dataLabel="Type"><span className="glodrik-tag">{TYPE_LABELS[inventoryType(inv)]}</span></Td>
                      <Td dataLabel="Hosts" className="glodrik-number">
                        <Link to={`/inventories/${inv.id}`} aria-label={`${inv.host_count} hosts of ${inv.name}`}>{inv.host_count}</Link>
                      </Td>
                      <Td dataLabel="Groups" className="glodrik-number">{inv.group_count}</Td>
                      <Td dataLabel="Sources">
                        {inv.sources.length ? (
                          <Link to={`/inventories/${inv.id}?tab=sources`} className="glodrik-tags glodrik-inventory-sources"
                            aria-label={`Sources of ${inv.name}`}>
                            {inv.sources.map((x) => <span key={x.id} className="glodrik-tag glodrik-mono">{x.name}</span>)}
                          </Link>
                        ) : <span className="glodrik-muted">–</span>}
                      </Td>
                      <Td dataLabel="Last sync" modifier="nowrap">
                        {last ? <Tooltip content={`Started ${formatTime(last)}`}><span tabIndex={0}>{formatAgo(last)}</span></Tooltip>
                          : <span className="glodrik-muted">–</span>}
                      </Td>
                      <Td dataLabel="Source status" modifier="nowrap">
                        {state === "none" ? <SyncStatus state="never" label={INVENTORY_STATE_LABELS.none} /> : (
                          <Link to={`/inventories/${inv.id}?tab=sources`} className="glodrik-project-status-link">
                            <SyncStatus state={state} label={INVENTORY_STATE_LABELS[state]} />
                          </Link>
                        )}
                      </Td>
                      <Td dataLabel="Owner" modifier="nowrap">{owners.ownerLabel(inv)}</Td>
                      <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                        <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }} justifyContent={{ default: "justifyContentFlexEnd" }}>
                          {maySync(inv) && (state === "failed"
                            ? <Button variant="secondary" size="sm" icon={<RedoIcon />} isDisabled={busy}
                                onClick={() => void sync([inv], true)}>Retry</Button>
                            : <Button variant="secondary" size="sm" icon={<SyncIcon />} isDisabled={busy || state === "syncing"}
                                onClick={() => void sync([inv])}>Sync</Button>)}
                          <RowMenu inv={inv} onEdit={() => navigate(`/inventories/${inv.id}/edit`)}
                            onAccess={() => setAccess(inv)} onDelete={() => setDeleting(inv)} />
                        </Flex>
                      </Td>
                    </Tr>
                  );
                })}
              </Tbody>
            </Table>
            {inventories.data && !shown.length && (
              <EmptyState titleText="No inventory matches" headingLevel="h2" variant="sm">
                <EmptyStateBody>
                  {filtered && <Button variant="link" isInline onClick={clearFilters}>Clear the filters</Button>}
                </EmptyStateBody>
              </EmptyState>
            )}
          </div>
        )}
        {all.length > 0 && <TableFooter {...paging.footer} noun={["inventory", "inventories"]} notes={keysHelp.hint} />}
      </PageSection>
      {access && <InventoryAccess inv={access} owners={owners} onClose={() => setAccess(null)} />}
      {deleting && (
        <ConfirmModal title={`Delete inventory ${deleting.name}?`} confirm="Delete inventory"
          action={() => api.delete(`/inventories/${deleting.id}`)} onClose={() => setDeleting(null)}
          onDone={() => { setDeleting(null); inventories.reload(); }}>
          Its {deleting.host_count} host{deleting.host_count === 1 ? "" : "s"} and {deleting.group_count} group
          {deleting.group_count === 1 ? "" : "s"} are deleted with it; past jobs keep their results. While templates
          use it, it can't be deleted.
        </ConfirmModal>
      )}
      {keysHelp.dialog}
    </>
  );
}

/** The row's "…": edit, access and delete, as far as the user may. */
function RowMenu({ inv, onEdit, onAccess, onDelete }: {
  inv: Inventory; onEdit: () => void; onAccess: () => void; onDelete: () => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Dropdown isOpen={open} onOpenChange={setOpen} popperProps={{ position: "end" }}
      toggle={(ref) => (
        <MenuToggle ref={ref} variant="plain" aria-label={`Actions for ${inv.name}`} isExpanded={open}
          onClick={() => setOpen((o) => !o)}><EllipsisHIcon /></MenuToggle>
      )}>
      <DropdownList>
        {can(inv, "edit") && <DropdownItem onClick={() => { setOpen(false); onEdit(); }}>Edit</DropdownItem>}
        <DropdownItem onClick={() => { setOpen(false); onAccess(); }}>Access</DropdownItem>
        {can(inv, "edit") && <Divider component="li" />}
        {can(inv, "edit") && <DropdownItem isDanger onClick={() => { setOpen(false); onDelete(); }}>Delete</DropdownItem>}
      </DropdownList>
    </Dropdown>
  );
}

function InventoryAccess({ inv, owners, onClose }: { inv: Inventory; owners: Owners; onClose: () => void }) {
  return (
    <AccessModal onClose={onClose}
      scopeNames={{ ...Object.fromEntries(owners.organizations.map((o) => [o.id, o.name])),
        ...Object.fromEntries(owners.teams.map((t) => [t.id, t.name])) }}
      scope={{ type: "inventory", id: inv.id, name: inv.name, organizationId: inv.organization_id,
        canAdmin: can(inv, "admin") }} />
  );
}

/** Host entries per inventory as one bar: the largest by name, the rest as "Other"; a part opens its inventory. */
function Coverage({ inventories }: { inventories: Inventory[] }) {
  const t = useChartTokens();
  const navigate = useNavigate();
  const total = inventories.reduce((n, i) => n + i.host_count, 0);
  const parts = useMemo(() => {
    const colors = categorical(t).filter((c) => c !== t.neutral);
    const sorted = [...inventories].filter((i) => i.host_count > 0).sort((a, b) => b.host_count - a.host_count);
    const named = sorted.slice(0, NAMED).map((i, n) => ({ key: i.id, label: i.name, color: colors[n % colors.length]!, value: i.host_count }));
    const rest = sorted.slice(NAMED).reduce((n, i) => n + i.host_count, 0);
    return rest ? [...named, { key: "other", label: `Other (${sorted.length - NAMED})`, color: t.neutral, value: rest }] : named;
  }, [inventories, t]);
  const open = (key: string) => { if (key !== "other") navigate(`/inventories/${key}`); };
  return (
    <ChartCard title="Inventory coverage"
      subtitle={<>{total} host entr{total === 1 ? "y" : "ies"} across {inventories.length} inventor{inventories.length === 1 ? "y" : "ies"}</>}>
      <div className="glodrik-share">
        <ShareBar parts={parts} label="Host entries per inventory" onPartClick={open} />
        {parts.length > 0
          ? <Legend direction="row" label="Host entries per inventory" items={parts.map((p) => ({ ...p, value: p.value }))} />
          : <span className="glodrik-muted glodrik-small">No hosts yet.</span>}
      </div>
    </ChartCard>
  );
}
