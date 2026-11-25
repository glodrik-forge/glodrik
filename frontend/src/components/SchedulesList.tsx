/** Schedules as a list (docs: design/schedules.md): the Schedules page has all of the organization's, a
 * template's, project's or inventory's Schedules tab its own (scope). A row opens the schedule's form; the
 * switch pauses and resumes it; the next run is in the browser's time, the rule in the schedule's. */
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import {
  Alert, Button, EmptyState, EmptyStateBody, Flex, SearchInput, Switch, Toolbar, ToolbarContent, ToolbarGroup,
  ToolbarItem, Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import AngleRightIcon from "@patternfly/react-icons/dist/esm/icons/angle-right-icon";
import OutlinedClockIcon from "@patternfly/react-icons/dist/esm/icons/outlined-clock-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import { api, can, type Schedule, type ScheduleTarget } from "../api";
import { ConfirmModal } from "./ConfirmModal";
import { FilterSelect } from "./FilterSelect";
import { formatAgo, formatIn, formatTime } from "./format";
import { RowMenu } from "./RowMenu";
import { StatusLabel } from "./StatusLabel";
import { TableFooter, usePaging } from "./TableFooter";
import { useListKeys } from "./useListKeys";
import { useLoad } from "./useLoad";

export const TARGET_LABELS: Record<ScheduleTarget, string> = {
  template: "Launch", project: "Project sync", inventory_source: "Inventory sync",
};
const TARGET_OPTIONS = (Object.keys(TARGET_LABELS) as ScheduleTarget[]).map((v) => ({ value: v, label: TARGET_LABELS[v] }));
type State = "active" | "paused" | "problem" | "done";
const STATE_LABELS: Record<State, string> = { active: "Active", paused: "Paused", problem: "Last run didn't start", done: "No more runs" };
const STATE_OPTIONS = (Object.keys(STATE_LABELS) as State[]).map((v) => ({ value: v, label: STATE_LABELS[v] }));

const state = (x: Schedule): State => (!x.enabled ? "paused" : x.last_error ? "problem" : !x.next_run_at ? "done" : "active");

export function targetLink(x: Schedule): string {
  return x.target_type === "template" ? `/templates/${x.target_id}` : x.target_type === "project" ? `/projects/${x.target_id}`
    : `/inventories/${x.inventory_id}?tab=sources`;
}

/** Where a new schedule for the scope starts: its target chosen. */
export function newScheduleUrl(scope: ScheduleScope): string {
  return scope.kind === "template" ? `/schedules/new?template=${scope.id}` : scope.kind === "project" ? `/schedules/new?project=${scope.id}`
    : scope.kind === "inventory" ? `/schedules/new?inventory=${scope.id}` : "/schedules/new";
}

export type ScheduleScope =
  | { kind: "organization"; id: string } | { kind: "template"; id: string } | { kind: "project"; id: string }
  | { kind: "inventory"; id: string };

export function SchedulesList({ scope, mayCreate, head }: {
  scope: ScheduleScope; mayCreate: boolean;
  /** Above the panel on a tab: the tab's own heading. */
  head?: React.ReactNode;
}) {
  const navigate = useNavigate();
  const query = scope.kind === "organization" ? `organization=${scope.id}` : `${scope.kind}=${scope.id}`;
  const schedules = useLoad((s) => api.get<Schedule[]>(`/schedules?${query}`, s), [query]);
  const [search, setSearch] = useState("");
  const [targets, setTargets] = useState<string[]>([]);
  const [states, setStates] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<Schedule | null>(null);
  const all = useMemo(() => schedules.data ?? [], [schedules.data]);
  const q = search.trim().toLowerCase();
  const shown = all.filter((x) => (!q || [x.name, x.description, x.target_name, x.text].some((v) => v.toLowerCase().includes(q)))
    && (!targets.length || targets.includes(x.target_type)) && (!states.length || states.includes(state(x))));
  const paging = usePaging(shown, JSON.stringify([search, targets, states]));
  const rows = paging.shown;
  const filtered = !!(q || targets.length || states.length);
  const clearFilters = () => { setSearch(""); setTargets([]); setStates([]); };
  const wide = scope.kind === "organization" || scope.kind === "inventory";
  const create = () => navigate(newScheduleUrl(scope));
  const edit = (x: Schedule) => navigate(`/schedules/${x.id}/edit`);

  async function toggle(x: Schedule, on: boolean) {
    setError(null);
    try {
      await api.patch(`/schedules/${x.id}`, { enabled: on });
      schedules.reload();
    } catch (e) {
      setError(`${x.name}: ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  const keysHelp = useListKeys({
    table: "table.glodrik-schedules", search: "input[aria-label='Find a schedule']", onNew: mayCreate ? create : undefined,
    actions: {
      p: (i) => { const x = rows[i]; if (x && can(x, "edit")) void toggle(x, !x.enabled); },
    },
    help: [{ keys: ["p"], label: "Pause or resume the schedule" }, ...(mayCreate ? [{ keys: ["n"], label: "New schedule" }] : [])],
  });

  return (
    <>
      {head}
      {(schedules.error || error) && <Alert variant="danger" isInline title={schedules.error ?? error} className="pf-v6-u-mb-md" />}
      {schedules.data && !all.length ? (
        <EmptyState titleText="No schedules yet" headingLevel="h2" icon={OutlinedClockIcon}>
          <EmptyStateBody>
            {scope.kind === "template" ? "Launch this template at set times: nightly, every second Monday, once tonight."
              : scope.kind === "organization" ? "Launch templates and sync projects and inventory sources at set times."
                : "Sync at set times, besides syncs on push or before launches."}
          </EmptyStateBody>
          {mayCreate && <Button onClick={create}>New schedule</Button>}
        </EmptyState>
      ) : (
        <div className="glodrik-panel">
          <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
            <ToolbarContent>
              <ToolbarItem>
                <SearchInput aria-label="Find a schedule" placeholder="Find a schedule…" value={search}
                  onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} />
              </ToolbarItem>
              <ToolbarGroup variant="filter-group">
                {scope.kind === "organization" && <FilterSelect category="Runs" options={TARGET_OPTIONS} chosen={targets} onChange={setTargets} />}
                <FilterSelect category="State" options={STATE_OPTIONS} chosen={states} onChange={setStates} />
              </ToolbarGroup>
              {mayCreate && scope.kind !== "organization" && (
                <ToolbarItem align={{ default: "alignEnd" }}>
                  <Button variant="secondary" icon={<PlusIcon />} onClick={create}>New schedule</Button>
                </ToolbarItem>
              )}
            </ToolbarContent>
          </Toolbar>
          <Table aria-label="Schedules" className="glodrik-schedules" variant="compact">
            <Thead>
              <Tr>
                <Th>Schedule</Th>
                {wide && <Th>Runs</Th>}
                <Th>When</Th>
                <Th modifier="nowrap">Next run</Th>
                <Th modifier="nowrap">Last run</Th>
                <Th modifier="nowrap">Active</Th>
                <Th screenReaderText="Actions" />
              </Tr>
            </Thead>
            <Tbody>
              {rows.map((x) => (
                <Tr key={x.id} isClickable onRowClick={(e) => { if (!(e?.target as HTMLElement).closest("a,button,input,label")) edit(x); }}
                  className={x.enabled && x.last_error ? "glodrik-row-failed" : undefined}>
                  <Td dataLabel="Schedule">
                    <Link to={`/schedules/${x.id}/edit`} className="glodrik-strong">{x.name}</Link>
                    {x.description && <div className="glodrik-muted glodrik-small glodrik-ellipsis">{x.description}</div>}
                    {x.enabled && x.last_error && (
                      <div className="glodrik-danger-text glodrik-small glodrik-ellipsis" title={x.last_error}>{x.last_error}</div>
                    )}
                  </Td>
                  {wide && (
                    <Td dataLabel="Runs">
                      <span className="glodrik-muted glodrik-small">{TARGET_LABELS[x.target_type]}</span>{" "}
                      <Link to={targetLink(x)}>{x.target_name}</Link>
                    </Td>
                  )}
                  <Td dataLabel="When">
                    {x.text}
                    {x.timezone !== Intl.DateTimeFormat().resolvedOptions().timeZone && (
                      <div className="glodrik-muted glodrik-small">{x.timezone}</div>
                    )}
                  </Td>
                  <Td dataLabel="Next run" modifier="nowrap">
                    {x.enabled && x.next_run_at
                      ? <Tooltip content={formatTime(x.next_run_at)}><span tabIndex={0}>{formatIn(x.next_run_at)}</span></Tooltip>
                      : <span className="glodrik-muted">{x.enabled ? "no more runs" : "paused"}</span>}
                  </Td>
                  <Td dataLabel="Last run" modifier="nowrap">
                    {x.last_job ? (
                      <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }} flexWrap={{ default: "nowrap" }}>
                        <StatusLabel status={x.last_job.status} onClick={() => navigate(`/jobs/${x.last_job!.id}`)} />
                        <Tooltip content={formatTime(x.last_job.created_at)}>
                          <span tabIndex={0} className="glodrik-muted glodrik-small">{formatAgo(x.last_job.created_at)}</span>
                        </Tooltip>
                      </Flex>
                    ) : <span className="glodrik-muted">–</span>}
                  </Td>
                  <Td dataLabel="Active">
                    <Switch id={`schedule-on-${x.id}`} aria-label={`${x.name} active`} isChecked={x.enabled}
                      isDisabled={!can(x, "edit")} onChange={(_e, on) => void toggle(x, on)} />
                  </Td>
                  <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                    <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }} justifyContent={{ default: "justifyContentFlexEnd" }}
                      alignItems={{ default: "alignItemsCenter" }}>
                      <RowMenu name={x.name} items={[
                        can(x, "edit") && { label: "Edit", onClick: () => edit(x) },
                        can(x, "edit") && { label: x.enabled ? "Pause" : "Resume", onClick: () => void toggle(x, !x.enabled) },
                        can(x, "edit") && { label: "Delete", onClick: () => setDeleting(x), danger: true },
                      ]} />
                      <AngleRightIcon className="glodrik-row-chevron" aria-hidden />
                    </Flex>
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
          {schedules.data && !shown.length && (
            <EmptyState titleText="No schedule matches" headingLevel="h2" variant="sm">
              <EmptyStateBody>
                {filtered && <Button variant="link" isInline onClick={clearFilters}>Clear the filters</Button>}
              </EmptyStateBody>
            </EmptyState>
          )}
        </div>
      )}
      {all.length > 0 && <TableFooter {...paging.footer} noun={["schedule", "schedules"]} notes={keysHelp.hint} />}
      {deleting && (
        <ConfirmModal title={`Delete schedule ${deleting.name}?`} confirm="Delete schedule"
          action={() => api.delete(`/schedules/${deleting.id}`)} onClose={() => setDeleting(null)}
          onDone={() => { setDeleting(null); schedules.reload(); }}>
          Its jobs are kept.
        </ConfirmModal>
      )}
      {keysHelp.dialog}
    </>
  );
}
