// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The execution environments list (docs: design/execution-environments.md): the images jobs run in, owned like
// credentials, by ansible-core and state; each opens its page (Environment.tsx), the form is a page of its own
// (EnvironmentForm.tsx).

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
} from "@patternfly/react-core";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api, can, type EnvironmentUsage, type ExecutionEnvironment, PULL_POLICIES } from "../api";
import { ChartCard, HBars, Legend, ShareBar, useChartTokens } from "../charts";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { CopyModal } from "../components/CopyModal";
import { CreateFirst } from "../components/CreateFirst";
import { EnvironmentStateBadge } from "../components/EnvironmentState";
import { FilterSelect } from "../components/FilterSelect";
import { LiveUpdates } from "../components/LiveUpdates";
import { RowActions } from "../components/RowActions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { LIVE_REFRESH_MS, SYNC_REFRESH_MS, useLiveRefresh } from "../components/useLiveRefresh";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { useUrlSearch } from "../components/useUrlSearch";
import {
  coreMinor,
  coreVersions,
  type EnvironmentState,
  inspecting,
  STATE_LABELS,
  STATES,
  stateOf,
  USE_LABELS,
} from "../environments";
import { KIND_ICONS, KIND_TONES, toneClass, tonedIcon } from "../kindIcons";
import { useOrg } from "../org";
import { useInTeam, useOwners } from "../owners";

const STATE_OPTIONS = STATES.map((value) => ({ value, label: STATE_LABELS[value] }));
const EnvIcon = KIND_ICONS.execution_environment;

export function EnvironmentsPage() {
  const { current: org } = useOrg();
  const owners = useOwners();
  const navigate = useNavigate();
  const ees = useInTeam(
    useLoad(
      (s) =>
        org
          ? api.get<ExecutionEnvironment[]>(`/execution-environments?organization=${org.id}`, s)
          : Promise.resolve([]),
      [org?.id],
    ),
    owners,
  );
  const [search, setSearch] = useUrlSearch();
  const [cores, setCores] = useState<string[]>([]);
  const [states, setStates] = useState<string[]>([]);
  const [ownerFilter, setOwnerFilter] = useState<string[]>([]);
  const [deleting, setDeleting] = useState<ExecutionEnvironment | null>(null);
  const [copying, setCopying] = useState<ExecutionEnvironment | null>(null);
  const [error, setError] = useState<string | null>(null);
  const all = useMemo(() => ees.data ?? [], [ees.data]);
  // Live updates, as on Projects: every 15 s, every 2 s while an inspection is under way.
  const [live, setLive] = useState(true);
  const interval = all.some(inspecting) ? SYNC_REFRESH_MS : LIVE_REFRESH_MS;
  useLiveRefresh(live, interval, ees.reload);

  const ownerOptions = useMemo(
    () =>
      [...new Set(all.map((e) => owners.ownerLabel(e)))]
        .sort()
        .map((o) => ({ value: o, label: o })),
    [all, owners],
  );
  const coreOptions = coreVersions(all).map((v) => ({ value: v, label: v }));
  const q = search.trim().toLowerCase();
  // Each chart counts what the other filters leave, without its own: its other parts stay choosable.
  const matches = (e: ExecutionEnvironment, skip?: "core" | "state") =>
    (!q || [e.name, e.image, e.description].some((v) => v?.toLowerCase().includes(q))) &&
    (skip === "core" || !cores.length || cores.includes(coreMinor(e))) &&
    (skip === "state" || !states.length || states.includes(stateOf(e))) &&
    (!ownerFilter.length || ownerFilter.includes(owners.ownerLabel(e)));
  const shown = all.filter((e) => matches(e));
  const { sorted, th } = useSort(
    shown,
    {
      name: (e) => e.name,
      image: (e) => e.image,
      core: (e) => e.inspection?.ansible_core,
      pull: (e) => PULL_POLICIES[e.pull],
      state: (e) => STATES.indexOf(stateOf(e)),
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, JSON.stringify([search, cores, states, ownerFilter]));
  const rows = paging.shown;
  const filtered = !!(q || cores.length || states.length || ownerFilter.length);
  const clearFilters = () => {
    setSearch("");
    setCores([]);
    setStates([]);
    setOwnerFilter([]);
  };
  const pick = (chosen: string[], set: (v: string[]) => void) => (k: string) =>
    set(chosen.length === 1 && chosen[0] === k ? [] : [k]);
  const mayCreate =
    owners.teams.some((t) => can(t, "edit")) || owners.organizations.some((o) => can(o, "edit"));

  async function inspect(e: ExecutionEnvironment) {
    setError(null);
    try {
      await api.post(`/execution-environments/${e.id}/inspect`, {});
      ees.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  useListKeys({
    table: "table.glodrik-environments",
    search: "input[aria-label='Find an environment']",
    onNew: mayCreate ? () => navigate("/environments/new") : undefined,
    actions: {
      e: (i) => {
        const e = rows[i];
        if (e && can(e, "edit")) navigate(`/environments/${e.id}/edit`);
      },
      i: (i) => {
        const e = rows[i];
        if (e && can(e, "use") && !inspecting(e)) void inspect(e);
      },
    },
    help: [
      { keys: ["i"], label: "Inspect the environment" },
      { keys: ["e"], label: "Edit the environment" },
      ...(mayCreate ? [{ keys: ["n"], label: "New environment" }] : []),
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
            <Title headingLevel="h1">Execution environments</Title>
            <p className="glodrik-muted">
              The images jobs and syncs run in, and what's inside them.
            </p>
          </div>
          <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}>
            <LiveUpdates active={live} onToggle={() => setLive((on) => !on)} interval={interval} />
            {mayCreate && (
              <Button icon={<PlusIcon />} onClick={() => navigate("/environments/new")}>
                New environment
              </Button>
            )}
          </Flex>
        </Flex>
        {all.length > 0 && (
          <EnvironmentCharts
            byCore={all.filter((e) => matches(e, "core"))}
            byState={all.filter((e) => matches(e, "state"))}
            coreOptions={coreOptions}
            cores={cores}
            states={states}
            onCore={pick(cores, setCores)}
            onState={pick(states, setStates)}
          />
        )}
      </PageSection>
      <PageSection isFilled>
        {(ees.error || error) && (
          <Alert variant="danger" isInline title={ees.error ?? error} className="pf-v6-u-mb-md" />
        )}
        {ees.data && !all.length ? (
          <EmptyState
            titleText="No execution environments yet"
            headingLevel="h2"
            icon={tonedIcon("execution_environment")}
          >
            {mayCreate && <CreateFirst what="execution environment" />}
          </EmptyState>
        ) : (
          <div className="glodrik-panel">
            <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput
                    aria-label="Find an environment"
                    placeholder="Find an environment…"
                    value={search}
                    onChange={(_e, v) => setSearch(v)}
                    onClear={() => setSearch("")}
                    style={{ minWidth: "18rem" }}
                  />
                </ToolbarItem>
                <ToolbarGroup variant="filter-group">
                  <FilterSelect
                    category="ansible-core"
                    options={coreOptions}
                    chosen={cores}
                    onChange={setCores}
                  />
                  <FilterSelect
                    category="State"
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
              </ToolbarContent>
            </Toolbar>
            <Table
              aria-label="Execution environments"
              variant="compact"
              className="glodrik-environments"
            >
              <Thead>
                <Tr>
                  <Th sort={th("name")}>Environment</Th>
                  <Th sort={th("image")}>Image</Th>
                  <Th sort={th("core")} modifier="nowrap">
                    ansible-core
                  </Th>
                  <Th sort={th("pull")} modifier="nowrap">
                    Pull
                  </Th>
                  <Th sort={th("state")}>State</Th>
                  <Th screenReaderText="Actions" />
                </Tr>
              </Thead>
              <Tbody>
                {rows.map((e) => (
                  <Tr key={e.id}>
                    <Td dataLabel="Environment">
                      <div className="glodrik-row-identity">
                        <span className="glodrik-row-icon">
                          <EnvIcon
                            className={toneClass(KIND_TONES.execution_environment)}
                            aria-hidden
                          />
                        </span>
                        <div>
                          <Link to={`/environments/${e.id}`} className="glodrik-name-link">
                            {e.name}
                          </Link>
                          <div className="glodrik-muted glodrik-ellipsis">
                            {owners.ownerLabel(e)}
                          </div>
                        </div>
                      </div>
                    </Td>
                    <Td dataLabel="Image" className="glodrik-mono glodrik-break">
                      {e.image}
                    </Td>
                    <Td dataLabel="ansible-core">
                      {e.inspection?.ansible_core ?? <span className="glodrik-muted">–</span>}
                    </Td>
                    <Td dataLabel="Pull" modifier="nowrap">
                      {PULL_POLICIES[e.pull]}
                    </Td>
                    <Td dataLabel="State">
                      <EnvironmentStateBadge ee={e} />
                    </Td>
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowActions
                        name={e.name}
                        main={
                          can(e, "use") && {
                            label: "Inspect",
                            icon: <SyncIcon />,
                            onClick: () => void inspect(e),
                            disabled: inspecting(e),
                          }
                        }
                        edit={can(e, "edit") && `/environments/${e.id}/edit`}
                        more={[can(e, "edit") && { label: "Copy", onClick: () => setCopying(e) }]}
                        remove={can(e, "edit") && (() => setDeleting(e))}
                      />
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
            {ees.data && !shown.length && (
              <EmptyState titleText="No environment matches" headingLevel="h2" variant="sm">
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
      {copying && (
        <CopyModal kind="execution_environment" item={copying} onClose={() => setCopying(null)} />
      )}
      {deleting && (
        <DeleteEnvironmentModal
          ee={deleting}
          onClose={() => setDeleting(null)}
          onDone={ees.reload}
        />
      )}
    </>
  );
}

/** Above the list: the environments by ansible-core version and by state, each for what the other filters leave;
 * a bar or a legend's item sets the filter. */
function EnvironmentCharts({
  byCore,
  byState,
  coreOptions,
  cores,
  states,
  onCore,
  onState,
}: {
  byCore: ExecutionEnvironment[];
  byState: ExecutionEnvironment[];
  coreOptions: { value: string; label: string }[];
  cores: string[];
  states: string[];
  onCore: (k: string) => void;
  onState: (k: string) => void;
}) {
  const t = useChartTokens();
  const colors: Record<EnvironmentState, string> = {
    ready: t.success,
    lacking: t.error,
    failed: t.danger,
    inspecting: t.progress,
    waiting: t.neutral,
    never: t.local,
  };
  const parts = STATES.map((st) => ({
    key: st,
    label: STATE_LABELS[st],
    color: colors[st],
    value: byState.filter((e) => stateOf(e) === st).length,
  }));
  const plural = (n: number) => `${n} environment${n === 1 ? "" : "s"}`;
  return (
    <div className="glodrik-stats-row glodrik-stats-row-two glodrik-page-charts">
      <ChartCard title="Environments by ansible-core" subtitle={plural(byCore.length)}>
        <HBars
          label="Environments per ansible-core version; select one to filter the list"
          categories={coreOptions.map((o) => o.label)}
          series={[
            {
              key: "environments",
              label: "Environments",
              color: t.teal,
              data: coreOptions.map((o) => byCore.filter((e) => coreMinor(e) === o.value).length),
            },
          ]}
          height={Math.max(80, coreOptions.length * 26)}
          onBarClick={(i) => {
            const o = coreOptions[i];
            if (o) onCore(o.value);
          }}
          chosen={coreOptions.flatMap((o, i) => (cores.includes(o.value) ? [i] : []))}
        />
      </ChartCard>
      <ChartCard title="State" subtitle={plural(byState.length)}>
        <div className="glodrik-share">
          <ShareBar parts={parts} label="Environments by state" onPartClick={onState} />
          <Legend
            direction="row"
            label="Environments by state: filter the list"
            selected={states}
            items={parts}
            onSelect={onState}
          />
        </div>
      </ChartCard>
    </div>
  );
}

/** Delete an environment, on the dialog blueprint: it as the bordered list, and what still uses it (which keeps it
 * from being deleted). usage: already loaded (its page); else loaded here. */
export function DeleteEnvironmentModal({
  ee,
  usage,
  onClose,
  onDone,
}: {
  ee: ExecutionEnvironment;
  usage?: EnvironmentUsage;
  onClose: () => void;
  onDone: () => void;
}) {
  const loaded = useLoad(
    (s) =>
      usage
        ? Promise.resolve(usage)
        : api.get<EnvironmentUsage>(`/execution-environments/${ee.id}/usage`, s),
    [ee.id, usage],
  );
  const uses = loaded.data?.uses ?? [];
  const hidden = loaded.data?.hidden ?? 0;
  const count = uses.length + hidden;
  return (
    <ConfirmModal
      title="Delete execution environment?"
      confirm="Delete environment"
      icon={<TrashIcon />}
      disabled={!loaded.data || count > 0}
      action={() => api.delete(`/execution-environments/${ee.id}`)}
      onClose={onClose}
      onDone={() => {
        onClose();
        onDone();
      }}
    >
      <DialogObject
        kind="execution_environment"
        label="Execution environment"
        name={ee.name}
        detail={<span className="glodrik-mono">{ee.image}</span>}
      />
      {count > 0 ? (
        <>
          <p>It can't be deleted while {count === 1 ? "this uses" : `these ${count} use`} it:</p>
          <ul className="glodrik-panel glodrik-dialog-list" aria-label="Used by">
            {uses.map((u) => (
              <li key={`${u.kind}:${u.id}`}>
                <span className="glodrik-break">
                  {USE_LABELS[u.kind]} <span className="glodrik-strong">{u.name}</span>
                </span>
              </li>
            ))}
            {hidden > 0 && <li className="glodrik-muted">{hidden} more you can't see</li>}
          </ul>
        </>
      ) : (
        <p>Workers keep the image; past jobs keep their record of it.</p>
      )}
    </ConfirmModal>
  );
}
