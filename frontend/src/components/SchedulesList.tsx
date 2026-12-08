// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Schedules as a list (docs: design/schedules.md): the Schedules page has all of the organization's, a
 * template's, project's or inventory's Schedules tab its own (scope). A row opens the schedule's form; the
 * switch pauses and resumes it; the next run is in the browser's time, the rule in the schedule's. */

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  SearchInput,
  Switch,
  Toolbar,
  ToolbarContent,
  ToolbarFilter,
  ToolbarGroup,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { api, can, type Schedule, type ScheduleTarget } from "../api";
import { useSort } from "../components/useSort";
import { type IconKind, KIND_ICONS, toneClass } from "../kindIcons";
import { useInTeam, useOwners } from "../owners";
import { ConfirmModal, DialogObject } from "./ConfirmModal";
import { KindLink } from "./DetailCard";
import { FilterSelect } from "./FilterSelect";
import { formatAgo, formatDate, formatDateTime, formatIn, formatTime } from "./format";
import { History, type TabHistory } from "./History";
import { PlannedRunsCard, runningOn, usePlannedRuns } from "./PlannedRuns";
import { RowActions } from "./RowActions";
import { StatusLabel } from "./StatusLabel";
import { TableFooter, usePaging } from "./TableFooter";
import { useListKeys } from "./useListKeys";
import { useLoad } from "./useLoad";

/** "2026-11-28 03:00": a planned run, in the browser's time. */
const formatWhen = (iso: string) => formatDateTime(iso);

export const TARGET_LABELS: Record<ScheduleTarget, string> = {
  template: "Launch",
  project: "Project sync",
  inventory_source: "Inventory sync",
  remote_source: "Remote source sync",
};
const TARGET_OPTIONS = (Object.keys(TARGET_LABELS) as ScheduleTarget[]).map((v) => ({
  value: v,
  label: TARGET_LABELS[v],
}));
type State = "active" | "paused" | "problem" | "done";
const STATE_LABELS: Record<State, string> = {
  active: "Active",
  paused: "Paused",
  problem: "Last run didn't start",
  done: "No more runs",
};
const STATE_OPTIONS = (Object.keys(STATE_LABELS) as State[]).map((v) => ({
  value: v,
  label: STATE_LABELS[v],
}));

const state = (x: Schedule): State =>
  !x.enabled ? "paused" : x.last_error ? "problem" : !x.next_run_at ? "done" : "active";

/** What a schedule runs as a kind, for its icon: a template's launch, a project's, an inventory's or a remote
 * source's sync. */
export const targetKind = (x: Schedule): IconKind =>
  x.target_type === "inventory_source" ? "inventory" : x.target_type;
const ScheduleIcon = KIND_ICONS.schedule;

export function targetLink(x: Schedule): string {
  return x.target_type === "template"
    ? `/templates/${x.target_id}`
    : x.target_type === "project"
      ? `/projects/${x.target_id}`
      : x.target_type === "remote_source"
        ? `/library/remote-sources/${x.target_id}`
        : `/inventories/${x.inventory_id}?tab=sources`;
}

/** Where a new schedule for the scope starts: its target chosen. */
export function newScheduleUrl(scope: ScheduleScope): string {
  return scope.kind === "template"
    ? `/schedules/new?template=${scope.id}`
    : scope.kind === "project"
      ? `/schedules/new?project=${scope.id}`
      : scope.kind === "inventory"
        ? `/schedules/new?inventory=${scope.id}`
        : scope.kind === "remote_source"
          ? `/schedules/new?remote_source=${scope.id}`
          : "/schedules/new";
}

export type ScheduleScope =
  | { kind: "organization"; id: string }
  | { kind: "template"; id: string }
  | { kind: "project"; id: string }
  | { kind: "inventory"; id: string }
  | { kind: "remote_source"; id: string };

export function SchedulesList({
  scope,
  mayCreate,
  head,
  history,
}: {
  scope: ScheduleScope;
  mayCreate: boolean;
  /** Below the list on a tab: its schedules' Recent changes. */
  history?: TabHistory;
  /** Above the panel on a tab: the tab's own heading. */
  head?: React.ReactNode;
}) {
  const navigate = useNavigate();
  const query =
    scope.kind === "organization" ? `organization=${scope.id}` : `${scope.kind}=${scope.id}`;
  const owners = useOwners();
  const schedules = useInTeam(
    useLoad((s) => api.get<Schedule[]>(`/schedules?${query}`, s), [query]),
    scope.kind === "organization" ? owners : null,
  );
  const [search, setSearch] = useState("");
  const [targets, setTargets] = useState<string[]>([]);
  const [states, setStates] = useState<string[]>([]);
  // A day of the planned runs narrows the list to the schedules running on it.
  const [day, setDay] = useState<number | null>(null);
  const planned = usePlannedRuns(query, schedules.data);
  const onDay = useMemo(
    () => (day === null ? null : runningOn(planned.data, day)),
    [planned.data, day],
  );
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<Schedule | null>(null);
  const all = useMemo(() => schedules.data ?? [], [schedules.data]);
  const q = search.trim().toLowerCase();
  const shown = all.filter(
    (x) =>
      (!q ||
        [x.name, x.description, x.target_name, x.text].some((v) => v.toLowerCase().includes(q))) &&
      (!targets.length || targets.includes(x.target_type)) &&
      (!states.length || states.includes(state(x))) &&
      (!onDay || onDay.has(x.id)),
  );
  const { sorted, th } = useSort(
    shown,
    {
      name: (x) => x.name,
      runs: (x) => x.target_name,
      when: (x) => x.text,
      next: (x) => (x.enabled && x.next_run_at ? new Date(x.next_run_at).getTime() : null),
      last: (x) => (x.last_job ? -new Date(x.last_job.created_at).getTime() : null),
      active: (x) => (x.enabled ? 0 : 1),
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, JSON.stringify([search, targets, states, day]));
  const rows = paging.shown;
  const filtered = !!(q || targets.length || states.length || day !== null);
  const clearFilters = () => {
    setSearch("");
    setTargets([]);
    setStates([]);
    setDay(null);
  };
  const wide = scope.kind === "organization" || scope.kind === "inventory";
  const create = () => navigate(newScheduleUrl(scope));
  // From an object's tab, the form goes back there (?from=tab); from the Schedules page, to it.
  const editUrl = (x: Schedule) =>
    `/schedules/${x.id}/edit${scope.kind === "organization" ? "" : "?from=tab"}`;

  async function toggle(x: Schedule, on: boolean) {
    setError(null);
    try {
      await api.patch(`/schedules/${x.id}`, { enabled: on });
      schedules.reload();
    } catch (e) {
      setError(`${x.name}: ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  useListKeys({
    table: "table.glodrik-schedules",
    search: "input[aria-label='Find a schedule']",
    onNew: mayCreate ? create : undefined,
    actions: {
      p: (i) => {
        const x = rows[i];
        if (x && can(x, "edit")) void toggle(x, !x.enabled);
      },
    },
    help: [
      { keys: ["p"], label: "Pause or resume the schedule" },
      ...(mayCreate ? [{ keys: ["n"], label: "New schedule" }] : []),
    ],
  });

  return (
    <>
      {head}
      {(schedules.error || error) && (
        <Alert
          variant="danger"
          isInline
          title={schedules.error ?? error}
          className="pf-v6-u-mb-md"
        />
      )}
      {/* The same page with no schedules: the planned runs empty, the list saying so. */}
      <PlannedRunsCard planned={planned.data} schedules={all} chosen={day} onDay={setDay} />
      <div className="glodrik-panel">
        <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput
                aria-label="Find a schedule"
                placeholder="Find a schedule…"
                value={search}
                onChange={(_e, v) => setSearch(v)}
                onClear={() => setSearch("")}
              />
            </ToolbarItem>
            <ToolbarGroup variant="filter-group">
              {scope.kind === "organization" && (
                <FilterSelect
                  category="Runs"
                  options={TARGET_OPTIONS}
                  chosen={targets}
                  onChange={setTargets}
                />
              )}
              <FilterSelect
                category="State"
                options={STATE_OPTIONS}
                chosen={states}
                onChange={setStates}
              />
              {day !== null && (
                <ToolbarFilter
                  categoryName="Runs on"
                  showToolbarItem={false}
                  deleteLabel={() => setDay(null)}
                  labels={[{ key: "day", node: formatDate(day, { weekday: true }) }]}
                >
                  {null}
                </ToolbarFilter>
              )}
            </ToolbarGroup>
            {mayCreate && scope.kind !== "organization" && (
              <ToolbarItem align={{ default: "alignEnd" }}>
                <Button variant="secondary" icon={<PlusIcon />} onClick={create}>
                  New schedule
                </Button>
              </ToolbarItem>
            )}
          </ToolbarContent>
        </Toolbar>
        <Table aria-label="Schedules" className="glodrik-schedules" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("name")} modifier="nowrap">
                Schedule
              </Th>
              {wide && (
                <Th sort={th("runs")} modifier="nowrap">
                  Runs
                </Th>
              )}
              <Th sort={th("when")}>When</Th>
              <Th sort={th("next")} modifier="nowrap">
                Next run
              </Th>
              <Th sort={th("last")} modifier="nowrap">
                Last run
              </Th>
              <Th sort={th("active")} modifier="nowrap">
                Active
              </Th>
              <Th screenReaderText="Actions" />
            </Tr>
          </Thead>
          <Tbody>
            {rows.map((x) => (
              <Tr
                key={x.id}
                className={x.enabled && x.last_error ? "glodrik-row-failed" : undefined}
              >
                <Td dataLabel="Schedule">
                  <span className="glodrik-schedule-name">
                    <ScheduleIcon
                      className={`glodrik-file-icon ${toneClass("automation")}`}
                      aria-hidden
                    />
                    {/* No page of its own: the pencil opens its form. */}
                    <span className="glodrik-strong" data-row-focus tabIndex={0}>
                      {x.name}
                    </span>
                  </span>
                  {x.description && (
                    <div className="glodrik-muted glodrik-small glodrik-ellipsis">
                      {x.description}
                    </div>
                  )}
                  {x.enabled && x.last_error && (
                    <div
                      className="glodrik-danger-text glodrik-small glodrik-ellipsis"
                      title={x.last_error}
                    >
                      {x.last_error}
                    </div>
                  )}
                </Td>
                {wide && (
                  <Td dataLabel="Runs">
                    <Tooltip content={TARGET_LABELS[x.target_type]}>
                      <KindLink kind={targetKind(x)} to={targetLink(x)}>
                        {x.target_name}
                      </KindLink>
                    </Tooltip>
                  </Td>
                )}
                <Td dataLabel="When">
                  {x.text}
                  {x.timezone !== Intl.DateTimeFormat().resolvedOptions().timeZone && (
                    <div className="glodrik-muted glodrik-small">{x.timezone}</div>
                  )}
                </Td>
                <Td dataLabel="Next run" modifier="nowrap">
                  {x.enabled && x.next_run_at ? (
                    <>
                      <div>{formatWhen(x.next_run_at)}</div>
                      <div className="glodrik-muted glodrik-small">{formatIn(x.next_run_at)}</div>
                    </>
                  ) : (
                    <span className="glodrik-muted">{x.enabled ? "no more runs" : "paused"}</span>
                  )}
                </Td>
                <Td dataLabel="Last run" modifier="nowrap">
                  {x.last_job ? (
                    <>
                      <StatusLabel
                        status={x.last_job.status}
                        onClick={() => navigate(`/jobs/${x.last_job!.id}`)}
                      />
                      <div className="glodrik-muted">
                        <Tooltip content={`Started ${formatTime(x.last_job.created_at)}`}>
                          <span tabIndex={0}>{formatAgo(x.last_job.created_at)}</span>
                        </Tooltip>
                      </div>
                    </>
                  ) : (
                    <span className="glodrik-muted">–</span>
                  )}
                </Td>
                <Td dataLabel="Active">
                  <Switch
                    id={`schedule-on-${x.id}`}
                    aria-label={`${x.name} active`}
                    isChecked={x.enabled}
                    isDisabled={!can(x, "edit")}
                    onChange={(_e, on) => void toggle(x, on)}
                  />
                </Td>
                <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                  <RowActions
                    name={x.name}
                    edit={can(x, "edit") && editUrl(x)}
                    remove={can(x, "edit") && (() => setDeleting(x))}
                  />
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
        {schedules.data && !shown.length && (
          <EmptyState
            titleText={all.length ? "No schedule matches" : "No schedules yet"}
            headingLevel="h2"
            variant="sm"
          >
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
      <TableFooter {...paging.footer} />
      {history && (
        <History
          title="Recent changes"
          {...history}
          path={`${history.path}?topic=schedules`}
          refresh={schedules.data}
        />
      )}
      {deleting && (
        <ConfirmModal
          title="Delete schedule?"
          confirm="Delete schedule"
          icon={<TrashIcon />}
          action={() => api.delete(`/schedules/${deleting.id}`)}
          onClose={() => setDeleting(null)}
          onDone={() => {
            setDeleting(null);
            schedules.reload();
          }}
        >
          <DialogObject
            label="Schedule"
            icon={<ScheduleIcon className={toneClass("automation")} aria-hidden />}
            name={deleting.name}
            chip={deleting.target_name}
          />
          <p>
            {deleting.enabled && deleting.next_run_at ? (
              <>
                No more runs start from it; the next was due {formatDateTime(deleting.next_run_at)}.
                Jobs it started stay in the job list.
              </>
            ) : (
              "Jobs it started stay in the job list."
            )}
          </p>
        </ConfirmModal>
      )}
    </>
  );
}
