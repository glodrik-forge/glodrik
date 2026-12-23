// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// An inventory's Hosts, Groups and Variables tabs (its Sources tab is InventorySources.tsx). Direct hosts and
// groups are added and edited on form pages (HostForm.tsx, GroupForm.tsx); sourced ones change only what the
// design allows.

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  SearchInput,
  Switch,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
} from "@patternfly/react-core";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import {
  api,
  can,
  type Group,
  type Host,
  type HostResult,
  type Inventory,
  type SourceRef,
} from "../api";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { CreateFirst } from "../components/CreateFirst";
import { KindLink } from "../components/DetailCard";
import { FilterSelect } from "../components/FilterSelect";
import { RowActions } from "../components/RowActions";
import { RunCommandsButton, type useRunCommands } from "../components/RunCommands";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { VarsBlock } from "../components/VarsBlock";
import {
  HOST_STATE_LABELS,
  hostState,
  LAST_RESULT_LABELS,
  type LastResult,
  ORIGIN_LABELS,
  originOf,
} from "../sources";
import { LargestGroupsCard, LastResultCard, OriginCard } from "./InventoryCharts";

const SOURCED = "It comes from a source: remove it there";
const ORIGIN_OPTIONS = Object.entries(ORIGIN_LABELS).map(([value, label]) => ({ value, label }));
const RESULT_OPTIONS = Object.entries(LAST_RESULT_LABELS).map(([value, label]) => ({
  value,
  label,
}));
const STATE_OPTIONS = Object.entries(HOST_STATE_LABELS).map(([value, label]) => ({ value, label }));
/** A chart's legend: that one value as the filter, or none when it's the only one chosen (as the credentials list). */
const pick = (chosen: string[], set: (v: string[]) => void) => (k: string) =>
  set(chosen.length === 1 && chosen[0] === k ? [] : [k]);
const byName = (a: { name: string }, b: { name: string }) =>
  a.name.localeCompare(b.name, undefined, { numeric: true });

/** Where a host or group comes from: its sources by name, and "direct" if it's also set directly (in Glodrik: the UI
 * or the API). */
export function Origin({ manual, sources }: { manual: boolean; sources: SourceRef[] }) {
  if (!sources.length) return <span className="glodrik-muted">Direct</span>;
  return (
    <span
      className="glodrik-tags"
      title="From git: only its credential, gateway and direct memberships change here"
    >
      {sources.map((x) => (
        <span key={x.id} className="glodrik-tag glodrik-mono">
          {x.name}
        </span>
      ))}
      {manual && <span className="glodrik-tag">direct</span>}
    </span>
  );
}

/** A host's switch (switched on by hand), with the sources that disable it beside it. */
export function HostSwitch({
  host,
  mayEdit,
  onToggle,
}: {
  host: Host;
  mayEdit: boolean;
  onToggle: (on: boolean) => void;
}) {
  return (
    <span className="glodrik-host-switch">
      <Switch
        id={`host-on-${host.id}`}
        aria-label={`${host.name} enabled`}
        isChecked={host.enabled}
        isDisabled={!mayEdit}
        onChange={(_e, on) => onToggle(on)}
      />
      {host.disabled_by.length > 0 && (
        <span
          className="glodrik-tag"
          title="Its enabled variable says it's off; the source's enabled variable decides"
        >
          off in {host.disabled_by.map((x) => x.name).join(", ")}
        </span>
      )}
    </span>
  );
}

export function HostsTab({
  inventory,
  hosts,
  onChange,
  runCommands,
}: {
  inventory: Inventory;
  hosts: Host[] | undefined;
  onChange: () => void;
  runCommands: ReturnType<typeof useRunCommands>;
}) {
  const navigate = useNavigate();
  const base = `/inventories/${inventory.id}/hosts`;
  const mayEdit = can(inventory, "edit");
  // Selected hosts: enabled or disabled, or Run commands on them.
  const maySelect = mayEdit || !runCommands.problem([inventory]);
  const [search, setSearch] = useState("");
  const [origins, setOrigins] = useState<string[]>([]);
  const [lastResults, setLastResults] = useState<string[]>([]);
  const [states, setStates] = useState<string[]>([]);
  const [deleting, setDeleting] = useState<Host | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const toggle = (id: string, on: boolean) =>
    setSelected((cur) => {
      const next = new Set(cur);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  async function setEnabled(ids: string[], enabled: boolean) {
    setError(null);
    setBusy(true);
    try {
      await api.post(`${base}/enabled`, { ids, enabled });
      setSelected(new Set());
      onChange();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  // Each host's latest result on the inventory, again when the hosts are (a sync, live updates).
  const results = useLoad(
    (s) => api.get<HostResult[]>(`/inventories/${inventory.id}/host-results`, s),
    [inventory.id, hosts],
  );
  const resultByName = useMemo(
    () => new Map((results.data ?? []).map((r) => [r.host, r])),
    [results.data],
  );
  const resultOf = (h: Host): LastResult => resultByName.get(h.name)?.result ?? "none";
  const all = hosts ?? [];
  const q = search.trim().toLowerCase();
  // Every filter, but `except` (a chart counts what the others leave).
  const matches = (h: Host, except?: "origin" | "result") =>
    (!states.length || states.includes(hostState(h))) &&
    (!q ||
      h.name.toLowerCase().includes(q) ||
      h.address.toLowerCase().includes(q) ||
      h.sources.some((x) => x.name.toLowerCase().includes(q))) &&
    (except === "origin" || !origins.length || origins.includes(originOf(h))) &&
    (except === "result" || !lastResults.length || lastResults.includes(resultOf(h)));
  const shown = all.filter((h) => matches(h)).sort(byName);
  const { sorted, th } = useSort(
    shown,
    {
      name: (h) => h.name,
      address: (h) => h.address,
      port: (h) => h.port ?? 0,
      from: (h) => [h.manual ? "Direct" : "", ...h.sources.map((x) => x.name)].join(" "),
      enabled: (h) => Object.keys(HOST_STATE_LABELS).indexOf(hostState(h)),
      result: (h) => Object.keys(LAST_RESULT_LABELS).indexOf(resultOf(h)),
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, JSON.stringify([q, origins, lastResults, states]));
  const chosen = all.filter((h) => selected.has(h.id));
  const allSelected = paging.shown.length > 0 && paging.shown.every((h) => selected.has(h.id));
  const clearFilters = () => {
    setSearch("");
    setOrigins([]);
    setLastResults([]);
    setStates([]);
  };
  useListKeys({
    table: "table.glodrik-inventory-hosts",
    search: "input[aria-label='Find a host']",
    onNew: mayEdit ? () => navigate(`${base}/new`) : undefined,
    actions: {
      e: (i) => {
        const h = paging.shown[i];
        if (h && mayEdit) navigate(`${base}/${h.id}/edit`);
      },
      x: (i) => {
        const h = paging.shown[i];
        if (h && maySelect) toggle(h.id, !selected.has(h.id));
      },
    },
    help: [
      { keys: ["e"], label: "Edit the host" },
      ...(maySelect ? [{ keys: ["x"], label: "Select the host" }] : []),
      ...(mayEdit ? [{ keys: ["n"], label: "New host" }] : []),
    ],
  });
  return (
    <>
      {all.length > 0 && (
        <div className="glodrik-stats-row glodrik-stats-row-two pf-v6-u-mb-md">
          <LastResultCard
            results={all.filter((h) => matches(h, "result")).map(resultOf)}
            chosen={lastResults}
            onSelect={pick(lastResults, setLastResults)}
          />
          <OriginCard
            origins={all.filter((h) => matches(h, "origin")).map(originOf)}
            noun="host"
            chosen={origins}
            onSelect={pick(origins, setOrigins)}
          />
        </div>
      )}
      {(results.error || error) && (
        <Alert variant="danger" isInline title={results.error ?? error} className="pf-v6-u-mb-md" />
      )}
      <div className="glodrik-panel">
        <Toolbar clearAllFilters={clearFilters}>
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput
                aria-label="Find a host"
                placeholder="Find a host by name, address or source"
                value={search}
                onChange={(_e, v) => setSearch(v)}
                onClear={() => setSearch("")}
              />
            </ToolbarItem>
            <ToolbarGroup variant="filter-group">
              <FilterSelect
                category="Last result"
                options={RESULT_OPTIONS}
                chosen={lastResults}
                onChange={setLastResults}
              />
              <FilterSelect
                category="Origin"
                options={ORIGIN_OPTIONS}
                chosen={origins}
                onChange={setOrigins}
              />
              <FilterSelect
                category="Enabled"
                options={STATE_OPTIONS}
                chosen={states}
                onChange={setStates}
              />
            </ToolbarGroup>
            <ToolbarItem>
              <RunCommandsButton
                inventories={[inventory]}
                names={chosen.map((h) => h.name)}
                runCommands={runCommands}
                selected={chosen.length}
              />
            </ToolbarItem>
            {mayEdit && chosen.length > 0 && (
              <ToolbarGroup>
                <ToolbarItem>
                  <Button
                    variant="secondary"
                    isDisabled={busy}
                    onClick={() =>
                      void setEnabled(
                        chosen.map((h) => h.id),
                        true,
                      )
                    }
                  >
                    Enable {chosen.length} selected
                  </Button>
                </ToolbarItem>
                <ToolbarItem>
                  <Button
                    variant="secondary"
                    isDisabled={busy}
                    onClick={() =>
                      void setEnabled(
                        chosen.map((h) => h.id),
                        false,
                      )
                    }
                  >
                    Disable {chosen.length} selected
                  </Button>
                </ToolbarItem>
              </ToolbarGroup>
            )}
            {mayEdit && (
              <ToolbarItem align={{ default: "alignEnd" }}>
                <Button icon={<PlusIcon />} onClick={() => navigate(`${base}/new`)}>
                  Add host
                </Button>
              </ToolbarItem>
            )}
          </ToolbarContent>
        </Toolbar>
        {hosts && !hosts.length ? (
          <EmptyState titleText="No hosts yet" headingLevel="h2" variant="sm">
            {mayEdit && <CreateFirst what="host" />}
          </EmptyState>
        ) : hosts && !paging.shown.length ? (
          <EmptyState titleText="No host matches" headingLevel="h2" variant="sm">
            <EmptyStateBody>
              <Button variant="link" isInline onClick={clearFilters}>
                Clear the filters
              </Button>
            </EmptyStateBody>
          </EmptyState>
        ) : (
          <Table aria-label="Hosts" variant="compact" className="glodrik-inventory-hosts">
            <Thead>
              <Tr>
                {maySelect && (
                  <Th
                    screenReaderText="Select"
                    className="glodrik-col-select"
                    select={{
                      isSelected: allSelected,
                      onSelect: (_e, on) => {
                        for (const h of paging.shown) toggle(h.id, on);
                      },
                    }}
                  />
                )}
                <Th sort={th("name")}>Host</Th>
                <Th sort={th("address")}>Address</Th>
                <Th sort={th("port")} className="glodrik-number">
                  Port
                </Th>
                <Th sort={th("from")}>From</Th>
                <Th sort={th("result")}>Last result</Th>
                <Th sort={th("enabled")}>Enabled</Th>
                <Th screenReaderText="Actions" />
              </Tr>
            </Thead>
            <Tbody>
              {paging.shown.map((h, n) => (
                <Tr key={h.id}>
                  {maySelect && (
                    <Td
                      select={{
                        rowIndex: n,
                        isSelected: selected.has(h.id),
                        onSelect: (_e, on) => toggle(h.id, on),
                      }}
                    />
                  )}
                  <Td dataLabel="Host">
                    <KindLink kind="host" to={`${base}/${h.id}`} className="glodrik-name-link">
                      {h.name}
                    </KindLink>
                    {hostState(h) !== "on" && (
                      <>
                        {" "}
                        <span className="glodrik-tag">Disabled</span>
                      </>
                    )}
                  </Td>
                  <Td dataLabel="Address" className="glodrik-mono">
                    {h.address}
                  </Td>
                  <Td dataLabel="Port" className="glodrik-number">
                    {h.port ?? "–"}
                  </Td>
                  <Td dataLabel="From">
                    <Origin manual={h.manual} sources={h.sources} />
                  </Td>
                  <Td dataLabel="Last result">
                    <LastResultBadge host={h.name} result={resultByName.get(h.name)} />
                  </Td>
                  <Td dataLabel="Enabled">
                    <HostSwitch
                      host={h}
                      mayEdit={mayEdit}
                      onToggle={(on) => void setEnabled([h.id], on)}
                    />
                  </Td>
                  <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                    <RowActions
                      name={h.name}
                      main={runCommands.rowAction(inventory, h.name)}
                      edit={mayEdit && `${base}/${h.id}/edit`}
                      remove={
                        mayEdit &&
                        (h.sources.length > 0 ? { disabled: SOURCED } : () => setDeleting(h))
                      }
                    />
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )}
      </div>
      {hosts && hosts.length > 0 && <TableFooter {...paging.footer} />}
      {deleting && (
        <ConfirmModal
          title="Delete host?"
          confirm="Delete host"
          icon={<TrashIcon />}
          action={() => api.delete(`${base}/${deleting.id}`)}
          onClose={() => setDeleting(null)}
          onDone={() => {
            setDeleting(null);
            onChange();
          }}
        >
          <DialogObject kind="host" label="Host" name={deleting.name} />
          <p>It leaves its groups. Past jobs keep their results for it.</p>
        </ConfirmModal>
      )}
    </>
  );
}

export function GroupsTab({
  inventory,
  groups,
  onChange,
  runCommands,
}: {
  inventory: Inventory;
  groups: Group[] | undefined;
  onChange: () => void;
  runCommands: ReturnType<typeof useRunCommands>;
}) {
  const navigate = useNavigate();
  const base = `/inventories/${inventory.id}/groups`;
  const mayEdit = can(inventory, "edit");
  // Selected groups: Run commands on their hosts.
  const maySelect = !runCommands.problem([inventory]);
  const [search, setSearch] = useState("");
  const [origins, setOrigins] = useState<string[]>([]);
  const [deleting, setDeleting] = useState<Group | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const toggle = (id: string, on: boolean) =>
    setSelected((cur) => {
      const next = new Set(cur);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  const all = groups ?? [];
  const q = search.trim().toLowerCase();
  const matches = (g: Group, except?: "origin") =>
    (!q ||
      g.name.toLowerCase().includes(q) ||
      g.sources.some((x) => x.name.toLowerCase().includes(q))) &&
    (except === "origin" || !origins.length || origins.includes(originOf(g)));
  const shown = all.filter((g) => matches(g)).sort(byName);
  const clearFilters = () => {
    setSearch("");
    setOrigins([]);
  };
  const parents = (g: Group) =>
    (groups ?? []).filter((p) => p.children.includes(g.name)).map((p) => p.name);
  const { sorted, th } = useSort(
    shown,
    {
      name: (g) => g.name,
      hosts: (g) => g.hosts.length,
      children: (g) => g.children.join(", "),
      in: (g) => parents(g).join(", "),
      priority: (g) => g.priority,
      from: (g) => [g.manual ? "Direct" : "", ...g.sources.map((x) => x.name)].join(" "),
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, JSON.stringify([q, origins]));
  const chosen = all.filter((g) => selected.has(g.id));
  const allSelected = paging.shown.length > 0 && paging.shown.every((g) => selected.has(g.id));
  useListKeys({
    table: "table.glodrik-inventory-groups",
    search: "input[aria-label='Find a group']",
    onNew: mayEdit ? () => navigate(`${base}/new`) : undefined,
    actions: {
      e: (i) => {
        const g = paging.shown[i];
        if (g && mayEdit) navigate(`${base}/${g.id}/edit`);
      },
      x: (i) => {
        const g = paging.shown[i];
        if (g && maySelect) toggle(g.id, !selected.has(g.id));
      },
    },
    help: [
      { keys: ["e"], label: "Edit the group" },
      ...(maySelect ? [{ keys: ["x"], label: "Select the group" }] : []),
      ...(mayEdit ? [{ keys: ["n"], label: "New group" }] : []),
    ],
  });
  return (
    <>
      {all.length > 0 && (
        <div className="glodrik-stats-row glodrik-stats-row-two pf-v6-u-mb-md">
          {/* A group's bar finds it in the list (or clears that again). */}
          <LargestGroupsCard
            groups={shown}
            chosen={all.some((g) => g.name === search) ? search : null}
            onSelect={(name) => setSearch((s) => (s === name ? "" : name))}
          />
          <OriginCard
            origins={all.filter((g) => matches(g, "origin")).map(originOf)}
            noun="group"
            chosen={origins}
            onSelect={pick(origins, setOrigins)}
          />
        </div>
      )}
      <div className="glodrik-panel">
        <Toolbar clearAllFilters={clearFilters}>
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput
                aria-label="Find a group"
                placeholder="Find a group by name or source"
                value={search}
                onChange={(_e, v) => setSearch(v)}
                onClear={() => setSearch("")}
              />
            </ToolbarItem>
            <ToolbarGroup variant="filter-group">
              <FilterSelect
                category="Origin"
                options={ORIGIN_OPTIONS}
                chosen={origins}
                onChange={setOrigins}
              />
            </ToolbarGroup>
            <ToolbarItem>
              <RunCommandsButton
                inventories={[inventory]}
                names={chosen.map((g) => g.name)}
                runCommands={runCommands}
                selected={chosen.length}
              />
            </ToolbarItem>
            {mayEdit && (
              <ToolbarItem align={{ default: "alignEnd" }}>
                <Button icon={<PlusIcon />} onClick={() => navigate(`${base}/new`)}>
                  Add group
                </Button>
              </ToolbarItem>
            )}
          </ToolbarContent>
        </Toolbar>
        {groups && !groups.length ? (
          <EmptyState titleText="No groups yet" headingLevel="h2" variant="sm">
            {mayEdit && <CreateFirst what="group" />}
          </EmptyState>
        ) : groups && !paging.shown.length ? (
          <EmptyState titleText="No group matches" headingLevel="h2" variant="sm">
            <EmptyStateBody>
              <Button variant="link" isInline onClick={clearFilters}>
                Clear the filters
              </Button>
            </EmptyStateBody>
          </EmptyState>
        ) : (
          <Table aria-label="Groups" variant="compact" className="glodrik-inventory-groups">
            <Thead>
              <Tr>
                {maySelect && (
                  <Th
                    screenReaderText="Select"
                    className="glodrik-col-select"
                    select={{
                      isSelected: allSelected,
                      onSelect: (_e, on) => {
                        for (const g of paging.shown) toggle(g.id, on);
                      },
                    }}
                  />
                )}
                <Th sort={th("name")}>Group</Th>
                <Th sort={th("hosts")} className="glodrik-number">
                  Hosts
                </Th>
                <Th sort={th("children")}>Child groups</Th>
                <Th sort={th("in")}>In</Th>
                <Th sort={th("priority")} className="glodrik-number">
                  Priority
                </Th>
                <Th sort={th("from")}>From</Th>
                <Th screenReaderText="Actions" />
              </Tr>
            </Thead>
            <Tbody>
              {paging.shown.map((g, n) => {
                const inGroups = parents(g);
                return (
                  <Tr key={g.id}>
                    {maySelect && (
                      <Td
                        select={{
                          rowIndex: n,
                          isSelected: selected.has(g.id),
                          onSelect: (_e, on) => toggle(g.id, on),
                        }}
                      />
                    )}
                    <Td dataLabel="Group">
                      <KindLink
                        kind="inventory"
                        to={`${base}/${g.id}`}
                        className="glodrik-name-link"
                      >
                        {g.name}
                      </KindLink>
                    </Td>
                    <Td dataLabel="Hosts" className="glodrik-number">
                      {g.hosts.length}
                    </Td>
                    <Td dataLabel="Child groups">
                      {g.children.join(", ") || <span className="glodrik-muted">–</span>}
                    </Td>
                    <Td dataLabel="In">
                      {inGroups.join(", ") || <span className="glodrik-muted">–</span>}
                    </Td>
                    <Td dataLabel="Priority" className="glodrik-number">
                      {g.priority ?? <span className="glodrik-muted">–</span>}
                    </Td>
                    <Td dataLabel="From">
                      <Origin manual={g.manual} sources={g.sources} />
                    </Td>
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowActions
                        name={g.name}
                        main={runCommands.rowAction(inventory, g.name)}
                        edit={mayEdit && `${base}/${g.id}/edit`}
                        remove={
                          mayEdit &&
                          (g.sources.length > 0 ? { disabled: SOURCED } : () => setDeleting(g))
                        }
                      />
                    </Td>
                  </Tr>
                );
              })}
            </Tbody>
          </Table>
        )}
      </div>
      {groups && groups.length > 0 && <TableFooter {...paging.footer} />}
      {deleting && (
        <ConfirmModal
          title="Delete group?"
          confirm="Delete group"
          icon={<TrashIcon />}
          action={() => api.delete(`${base}/${deleting.id}`)}
          onClose={() => setDeleting(null)}
          onDone={() => {
            setDeleting(null);
            onChange();
          }}
        >
          <DialogObject kind="inventory" label="Inventory group" name={deleting.name} />
          <p>
            Its hosts and child groups stay in the inventory but lose its variables. Templates or
            limits naming it no longer match anything.
          </p>
        </ConfirmModal>
      )}
    </>
  );
}

/** The inventory's own variables for "all" and those in effect with its sources'. Editing is a dialog: one field. */
/** The Variables tab, as NetBox shows a device's config contexts: group_vars/all as jobs get it, beside the layers it's
 * made of in the order they apply: the inventory's direct variables first, then each source's group_vars/all, a later
 * one replacing a variable whole. The direct ones are edited in the
 * inventory's form. */
export function VariablesTab({ inventory }: { inventory: Inventory }) {
  const own = inventory.vars;
  const sources = inventory.source_vars ?? [];
  return (
    <div className="glodrik-card-grid">
      <VarsBlock
        title="group_vars/all"
        subtitle={sources.length ? "Direct, then each source in order" : undefined}
        vars={inventory.vars_in_effect ?? own}
      />
      <div className="glodrik-card-column">
        <VarsBlock
          title="Direct"
          subtitle={sources.length ? "Sources override these" : undefined}
          vars={own}
        />
        {sources.map((x) => (
          <VarsBlock key={x.id} title={x.name} subtitle={`Source ${x.position}`} vars={x.vars} />
        ))}
      </div>
    </div>
  );
}

/** A host's (or a group's hosts') latest result on the inventory as a badge, opening that job, a host's with only its output. */
export function LastResultBadge({
  host,
  result,
}: {
  host?: string;
  result?: Pick<HostResult, "result" | "job_id" | "job_number">;
}) {
  if (!result) return <span className="glodrik-muted">{LAST_RESULT_LABELS.none}</span>;
  return (
    <Link
      to={
        host ? `/jobs/${result.job_id}?host=${encodeURIComponent(host)}` : `/jobs/${result.job_id}`
      }
      title={`Job #${result.job_number}`}
      className={`glodrik-badge glodrik-badge-compact glodrik-result-${result.result}`}
    >
      {LAST_RESULT_LABELS[result.result]}
    </Link>
  );
}
