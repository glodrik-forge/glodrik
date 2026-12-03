// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import {
  Alert,
  AlertActionCloseButton,
  Button,
  Dropdown,
  DropdownItem,
  DropdownList,
  EmptyState,
  EmptyStateBody,
  Flex,
  MenuToggle,
  MenuToggleAction,
  PageSection,
  SearchInput,
  Select,
  SelectList,
  SelectOption,
  Title,
  Toolbar,
  ToolbarContent,
  ToolbarFilter,
  ToolbarGroup,
  ToolbarItem,
} from "@patternfly/react-core";
import AngleRightIcon from "@patternfly/react-icons/dist/esm/icons/angle-right-icon";
import CalendarAltIcon from "@patternfly/react-icons/dist/esm/icons/calendar-alt-icon";
import CogIcon from "@patternfly/react-icons/dist/esm/icons/cog-icon";
import DownloadIcon from "@patternfly/react-icons/dist/esm/icons/download-icon";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import UserIcon from "@patternfly/react-icons/dist/esm/icons/user-icon";
import UserSecretIcon from "@patternfly/react-icons/dist/esm/icons/user-secret-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import {
  type AuditActivity,
  type AuditCheck,
  type AuditEntry,
  type AuditPage,
  api,
  download,
  type User,
} from "../api";
import { actorKind, eventSubline, eventTitle, typeLabel } from "../audit";
import { ChartCard, TimeBars, useChartTokens } from "../charts";
import { EventDetails, Result } from "../components/EventDetails";
import { FilterSelect } from "../components/FilterSelect";
import { LiveUpdates } from "../components/LiveUpdates";
import { DEFAULT_PER_PAGE, PER_PAGE, TableFooter } from "../components/TableFooter";
import { useLatest } from "../components/useLatest";
import { useListKeys } from "../components/useListKeys";
import { LIVE_REFRESH_MS, useLiveRefresh } from "../components/useLiveRefresh";
import { useLoad } from "../components/useLoad";
import { sortHeader } from "../components/useSort";
import { useOrg } from "../org";
import "./audit-log.css";
import { formatDate, formatDateTime, TIME_ZONE } from "../components/format";

const DAY = 864e5;
const RANGES = [
  { key: "24h", label: "Last 24 hours", ms: DAY },
  { key: "7d", label: "Last 7 days", ms: 7 * DAY },
  { key: "30d", label: "Last 30 days", ms: 30 * DAY },
  { key: "90d", label: "Last 90 days", ms: 90 * DAY },
  { key: "all", label: "All time", ms: 0 },
] as const;
type RangeKey = (typeof RANGES)[number]["key"];

/** The action filter's choices and the API's action values they stand for. */
const KINDS: { value: string; label: string; actions: string[] }[] = [
  { value: "created", label: "Created", actions: ["*.created"] },
  { value: "changed", label: "Changed", actions: ["*.updated"] },
  { value: "deleted", label: "Deleted", actions: ["*.deleted"] },
  {
    value: "access",
    label: "Access and members",
    actions: ["grant.", "user_group.member_added", "user_group.member_removed"],
  },
  {
    value: "runs",
    label: "Launches, syncs and cancels",
    actions: [
      "template.launched",
      "job.relaunched",
      "project.synced",
      "job.canceled",
      "job.certificate_issued",
    ],
  },
  { value: "sessions", label: "Sign-ins", actions: ["session."] },
];
const RESULTS = [
  { value: "success", label: "Success" },
  { value: "failed", label: "Failed" },
];
/** The columns the API sorts the log by; newest first unless a header says otherwise. */
const SORTS = ["time", "actor", "action", "result"];

/** The chart's categories, as the API counts them. */
const CATEGORIES = [
  { key: "configuration", label: "Configuration" },
  { key: "access", label: "Access" },
  { key: "authentication", label: "Authentication" },
  { key: "runs", label: "Runs" },
] as const;
type Counts = Record<(typeof CATEGORIES)[number]["key"], number>;

const dayKey = (d: Date) =>
  new Date(d.getTime() - d.getTimezoneOffset() * 60e3).toISOString().slice(0, 10);
const dayLabel = (key: string) => formatDate(`${key}T12:00:00`, { year: false });

/** Entries per day and category, as stacked bars; more than six weeks go by week. */
function ActivityChart({ activity, start }: { activity?: AuditActivity; start: number | null }) {
  const bars = useMemo(() => {
    const byDay = new Map((activity?.days ?? []).map((d) => [d.day, d]));
    const first =
      start !== null
        ? new Date(start)
        : activity?.days[0]
          ? new Date(`${activity.days[0].day}T12:00:00`)
          : new Date();
    const days: { key: string; counts: Counts }[] = [];
    const today = dayKey(new Date());
    for (
      let t = new Date(first.getFullYear(), first.getMonth(), first.getDate(), 12).getTime();
      dayKey(new Date(t)) <= today;
      t += DAY
    ) {
      const key = dayKey(new Date(t));
      const d = byDay.get(key);
      days.push({
        key,
        counts: {
          configuration: d?.configuration ?? 0,
          access: d?.access ?? 0,
          authentication: d?.authentication ?? 0,
          runs: d?.runs ?? 0,
        },
      });
    }
    if (days.length <= 42)
      return days.map((d) => ({ ...d, label: dayLabel(d.key), title: dayLabel(d.key) }));
    const weeks: { key: string; counts: Counts; label: string; title: string }[] = [];
    for (let i = 0; i < days.length; i += 7) {
      const chunk = days.slice(i, i + 7);
      const counts = { configuration: 0, access: 0, authentication: 0, runs: 0 };
      for (const d of chunk) for (const c of CATEGORIES) counts[c.key] += d.counts[c.key];
      weeks.push({
        key: chunk[0]!.key,
        counts,
        label: dayLabel(chunk[0]!.key),
        title: `${dayLabel(chunk[0]!.key)} – ${dayLabel(chunk[chunk.length - 1]!.key)}`,
      });
    }
    return weeks;
  }, [activity, start]);
  const t = useChartTokens();
  const colors: Record<keyof Counts, string> = t.audit;
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  const series = useMemo(
    () =>
      CATEGORIES.map((c) => ({
        key: c.key,
        label: c.label,
        color: colors[c.key],
        data: bars.map((b) => b.counts[c.key]),
      })),
    [bars, t],
  );
  const totals = CATEGORIES.map((c) => ({
    key: c.key,
    label: c.label,
    color: colors[c.key],
    value: bars.reduce((sum, b) => sum + b.counts[c.key], 0),
  }));
  const total = totals.reduce((s, c) => s + c.value, 0);
  return (
    <div className="glodrik-page-charts">
      <ChartCard
        title="Audit activity"
        subtitle={`${total.toLocaleString()} events, by ${bars.length > 42 ? "week" : "day"}`}
        legend={totals}
      >
        <TimeBars
          label="Audit events per day and category"
          labels={bars.map((b) => b.label)}
          titles={bars.map((b) => b.title)}
          series={series}
          height={170}
        />
      </ChartCard>
    </div>
  );
}

/** System admins check the whole chain on request (it reads every entry): a rare action, so in the page's "⋮"; the
 * result as an inline alert below the heading. */
function useChainCheck() {
  const [state, setState] = useState<{ busy: boolean; result?: AuditCheck; error?: string }>({
    busy: false,
  });
  async function check() {
    setState({ busy: true });
    try {
      setState({ busy: false, result: await api.get<AuditCheck>("/audit/verify") });
    } catch (err) {
      setState({ busy: false, error: err instanceof Error ? err.message : String(err) });
    }
  }
  const r = state.result;
  const close = {
    actionClose: <AlertActionCloseButton onClose={() => setState({ busy: false })} />,
  };
  const alert = state.busy ? (
    <Alert variant="info" isInline title="Checking every entry against the hash chain…" />
  ) : r?.ok ? (
    <Alert
      variant="success"
      isInline
      {...close}
      title={`Intact: ${r.entries.toLocaleString()} entries checked, none changed, removed or put in between`}
    />
  ) : r ? (
    <Alert
      variant="danger"
      isInline
      {...close}
      title={`Entry #${r.broken_at} doesn't fit the chain: ${r.reason}`}
    />
  ) : state.error ? (
    <Alert variant="danger" isInline {...close} title={state.error} />
  ) : null;
  return { check, busy: state.busy, alert };
}

function ActorCell({ e }: { e: AuditEntry }) {
  const icon =
    e.actor_type === "user" ? (
      <UserIcon />
    ) : e.actor_type === "system" ? (
      <CogIcon />
    ) : (
      <UserSecretIcon />
    );
  return (
    <span className="glodrik-audit-actor">
      <span className="glodrik-audit-actor-icon" aria-hidden>
        {icon}
      </span>
      <span>
        <strong>{e.actor_name}</strong>
        <span className="glodrik-muted glodrik-small">{actorKind(e)}</span>
      </span>
    </span>
  );
}

const formatWhen = (iso: string) => formatDateTime(iso, { seconds: true });

/** The audit log: every change in Glodrik, who made it and when, for the organization chosen in the sidebar
 * (system admins also see users and sign-ins, which belong to none). Organization admins see their
 * organizations' entries. Filters and the entry shown live in the URL. */
export function AuditLogPage({ me }: { me: User }) {
  const { current } = useOrg();
  const [params, setParams] = useSearchParams();
  const range = (
    RANGES.some((r) => r.key === params.get("range")) ? params.get("range") : "7d"
  ) as RangeKey;
  const kinds = params.getAll("kind").filter((k) => KINDS.some((x) => x.value === k));
  const types = params.getAll("type");
  const actors = params.getAll("actor");
  const results = params.getAll("result").filter((o) => RESULTS.some((x) => x.value === o));
  const q = params.get("q") ?? "";
  // One object's entries and its parts', from its history ("View audit log").
  const object = params.get("object");
  const objectName = params.get("object_name") ?? object;
  const selectedId = Number(params.get("event")) || null;
  const sort = {
    key: SORTS.find((k) => k === params.get("sort")) ?? "time",
    dir: params.get("dir") === "asc" ? "asc" : "desc",
  } as const;
  const th = sortHeader(SORTS, sort, (by) =>
    update({
      sort: by.key === "time" && by.dir === "desc" ? null : by.key,
      dir: by.key === "time" && by.dir === "desc" ? null : by.dir,
    }),
  );
  const page = Math.max(1, Number(params.get("page")) || 1);
  const perPage = PER_PAGE.includes(Number(params.get("rows")))
    ? Number(params.get("rows"))
    : DEFAULT_PER_PAGE;
  const [search, setSearch] = useState(q);
  const [now] = useState(() => Math.floor(Date.now() / 60e3) * 60e3);
  const [rangeOpen, setRangeOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [live, setLive] = useState(true);
  const [menu, setMenu] = useState(false);
  const chain = useChainCheck();

  function update(changes: Record<string, string | string[] | null>) {
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
        for (const [k, v] of Object.entries(changes)) {
          next.delete(k);
          for (const x of v === null ? [] : Array.isArray(v) ? v : [v])
            if (x !== "") next.append(k, x);
        }
        if (!("page" in changes) && !("event" in changes) && !("rows" in changes))
          next.delete("page");
        return next;
      },
      { replace: true },
    );
  }
  const latestUpdate = useLatest(update);
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  useEffect(() => {
    if (search === q) return;
    const t = setTimeout(() => latestUpdate.current({ q: search || null }), 300);
    return () => clearTimeout(t);
  }, [search]);

  const ms = RANGES.find((x) => x.key === range)!.ms;
  const start = ms ? now - ms : null;
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  const query = useMemo(() => {
    const qs = new URLSearchParams();
    if (start !== null) qs.set("start", new Date(start).toISOString());
    if (current) qs.append("organization", current.id);
    if (me.is_admin && current) qs.append("organization", "none"); // users and sign-ins belong to no organization
    for (const k of kinds)
      for (const a of KINDS.find((x) => x.value === k)!.actions) qs.append("action", a);
    for (const t of types) qs.append("object_type", t);
    for (const a of actors) qs.append("actor", a);
    for (const r of results) qs.append("result", r);
    if (q) qs.set("q", q);
    if (object) qs.set("object", object);
    return qs.toString();
  }, [
    start,
    current?.id,
    me.is_admin,
    kinds.join(),
    types.join(),
    actors.join(),
    results.join(),
    q,
    object,
  ]);
  const log = useLoad(
    (s) =>
      api.get<AuditPage>(
        `/audit?${query}&sort=${sort.key}&dir=${sort.dir}&limit=${perPage}&offset=${(page - 1) * perPage}`,
        s,
      ),
    [query, sort.key, sort.dir, page, perPage],
  );
  const activity = useLoad(
    (s) =>
      api.get<AuditActivity>(`/audit/activity?${query}&tz=${encodeURIComponent(TIME_ZONE)}`, s),
    [query],
  );
  const data = log.data;
  const items = data?.items ?? [];
  // The entry shown: from this page, or loaded on its own (a link to it).
  const onPage = items.find((e) => e.id === selectedId);
  const single = useLoad(
    (s) =>
      selectedId && !onPage
        ? api.get<AuditEntry>(`/audit/${selectedId}`, s)
        : Promise.resolve(undefined),
    [selectedId, !!onPage],
  );
  const selected = onPage ?? (single.data?.id === selectedId ? single.data : undefined);
  const select = (id: number | null) => update({ event: id === null ? null : String(id) });
  useLiveRefresh(live, LIVE_REFRESH_MS, () => {
    log.reload();
    activity.reload();
  });

  const filtered = !!(
    kinds.length ||
    types.length ||
    actors.length ||
    results.length ||
    q ||
    object
  );
  const clearFilters = () => {
    setSearch("");
    update({
      kind: null,
      type: null,
      actor: null,
      result: null,
      q: null,
      object: null,
      object_name: null,
    });
  };

  async function exportAs(format: "csv" | "jsonl") {
    setError(null);
    try {
      await download(`/audit/export?${query}&format=${format}`, `audit-log.${format}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  useListKeys({
    table: "table.glodrik-audit-table",
    search: "input[aria-label='Find in the audit log']",
    help: [{ keys: ["Enter"], label: "Show the event's details" }],
  });

  const typeOptions = [...new Set([...(data?.object_types ?? []), ...types])].map((t) => ({
    value: t,
    label: typeLabel(t),
  }));
  const actorOptions = [...new Set([...(data?.actors ?? []), ...actors])].map((a) => ({
    value: a,
    label: a,
  }));
  const where = current ? current.name : "Glodrik";

  return (
    <>
      <PageSection>
        <Flex
          justifyContent={{ default: "justifyContentSpaceBetween" }}
          alignItems={{ default: "alignItemsFlexStart" }}
          flexWrap={{ default: "wrap" }}
          gap={{ default: "gapMd" }}
        >
          <div>
            <Title headingLevel="h1">Audit log</Title>
            <p className="glodrik-muted">
              Changes and security events across {where}, unchangeable.
            </p>
          </div>
          <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}>
            <LiveUpdates
              active={live}
              onToggle={() => setLive((on) => !on)}
              interval={LIVE_REFRESH_MS}
            />
            <Select
              isOpen={rangeOpen}
              onOpenChange={setRangeOpen}
              selected={range}
              popperProps={{ position: "end" }}
              onSelect={(_e, v) => {
                update({ range: v === "7d" ? null : String(v) });
                setRangeOpen(false);
              }}
              toggle={(ref) => (
                <MenuToggle
                  ref={ref}
                  icon={<CalendarAltIcon />}
                  onClick={() => setRangeOpen((o) => !o)}
                  isExpanded={rangeOpen}
                >
                  {RANGES.find((r) => r.key === range)!.label}
                </MenuToggle>
              )}
            >
              <SelectList>
                {RANGES.map((r) => (
                  <SelectOption key={r.key} value={r.key}>
                    {r.label}
                  </SelectOption>
                ))}
              </SelectList>
            </Select>
            <Dropdown
              isOpen={exportOpen}
              onOpenChange={setExportOpen}
              popperProps={{ position: "end" }}
              onSelect={() => setExportOpen(false)}
              toggle={(ref) => (
                <MenuToggle
                  ref={ref}
                  variant="secondary"
                  className="glodrik-audit-export"
                  isExpanded={exportOpen}
                  onClick={() => setExportOpen((o) => !o)}
                  isDisabled={!data?.total}
                  aria-label="More export formats"
                  splitButtonItems={[
                    <MenuToggleAction
                      key="csv"
                      onClick={() => void exportAs("csv")}
                      aria-label="Export CSV"
                    >
                      <DownloadIcon /> Export CSV
                    </MenuToggleAction>,
                  ]}
                />
              )}
            >
              <DropdownList>
                <DropdownItem
                  onClick={() => void exportAs("jsonl")}
                  description="Every field, as SIEMs read it"
                >
                  JSON lines
                </DropdownItem>
              </DropdownList>
            </Dropdown>
            {me.is_admin && (
              <Dropdown
                isOpen={menu}
                onOpenChange={setMenu}
                popperProps={{ position: "end" }}
                toggle={(ref) => (
                  <MenuToggle
                    ref={ref}
                    variant="plain"
                    className="glodrik-kebab"
                    aria-label="More actions"
                    isExpanded={menu}
                    onClick={() => setMenu((o) => !o)}
                  >
                    <EllipsisVIcon />
                  </MenuToggle>
                )}
              >
                <DropdownList>
                  <DropdownItem
                    isDisabled={chain.busy}
                    onClick={() => {
                      setMenu(false);
                      void chain.check();
                    }}
                    description="That no entry was changed, removed or put in between"
                  >
                    Check integrity
                  </DropdownItem>
                </DropdownList>
              </Dropdown>
            )}
          </Flex>
        </Flex>
        {chain.alert && <div className="pf-v6-u-mt-md">{chain.alert}</div>}
        <ActivityChart activity={activity.data} start={start} />
      </PageSection>
      <PageSection isFilled className="glodrik-audit">
        {(log.error || activity.error || error) && (
          <Alert variant="danger" isInline isPlain title={log.error ?? activity.error ?? error} />
        )}
        <div className={selected ? "glodrik-details-split" : undefined}>
          <div>
            <div className="glodrik-panel glodrik-audit-list">
              <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
                <ToolbarContent>
                  <ToolbarItem>
                    <SearchInput
                      aria-label="Find in the audit log"
                      placeholder="Find an event…"
                      value={search}
                      onChange={(_e, v) => setSearch(v)}
                      onClear={() => setSearch("")}
                      style={{ minWidth: "18rem" }}
                    />
                  </ToolbarItem>
                  <ToolbarGroup variant="filter-group">
                    {object && (
                      <ToolbarFilter
                        categoryName="Of"
                        labels={[{ key: object, node: objectName }]}
                        deleteLabel={() => update({ object: null, object_name: null })}
                      >
                        {null}
                      </ToolbarFilter>
                    )}
                    <FilterSelect
                      category="Actor"
                      options={actorOptions}
                      chosen={actors}
                      onChange={(v) => update({ actor: v })}
                    />
                    <FilterSelect
                      category="Action"
                      options={KINDS}
                      chosen={kinds}
                      onChange={(v) => update({ kind: v })}
                    />
                    <FilterSelect
                      category="Resource"
                      options={typeOptions}
                      chosen={types}
                      onChange={(v) => update({ type: v })}
                    />
                    <FilterSelect
                      category="Result"
                      options={RESULTS}
                      chosen={results}
                      onChange={(v) => update({ result: v })}
                    />
                  </ToolbarGroup>
                </ToolbarContent>
              </Toolbar>
              <Table aria-label="Audit log" variant="compact" className="glodrik-audit-table">
                <Thead>
                  <Tr>
                    <Th sort={th("time")}>Time</Th>
                    <Th sort={th("actor")}>Actor</Th>
                    <Th sort={th("action")}>Action / resource</Th>
                    <Th sort={th("result")} className="glodrik-audit-result">
                      Result
                    </Th>
                    <Th screenReaderText="Details" />
                  </Tr>
                </Thead>
                <Tbody>
                  {items.map((e) => {
                    const chosen = e.id === selected?.id;
                    return (
                      <Tr
                        key={e.id}
                        isClickable
                        isRowSelected={chosen}
                        onRowClick={() => select(e.id)}
                        className={chosen ? "glodrik-row-chosen" : undefined}
                      >
                        <Td dataLabel="Time" className="glodrik-audit-time">
                          {formatWhen(e.time)}
                        </Td>
                        <Td dataLabel="Actor">
                          <ActorCell e={e} />
                        </Td>
                        <Td dataLabel="Action / resource">
                          <button
                            type="button"
                            className="glodrik-row-button"
                            data-row-focus
                            aria-pressed={chosen}
                            onClick={(ev) => {
                              ev.stopPropagation();
                              select(e.id);
                            }}
                          >
                            {eventTitle(e.action)}
                          </button>
                          <div className="glodrik-muted glodrik-small">{eventSubline(e)}</div>
                        </Td>
                        <Td dataLabel="Result" className="glodrik-audit-result">
                          <Result e={e} />
                        </Td>
                        <Td className="glodrik-audit-open">
                          <AngleRightIcon className="glodrik-row-chevron" aria-hidden />
                        </Td>
                      </Tr>
                    );
                  })}
                </Tbody>
              </Table>
              {data && !items.length && (
                <EmptyState
                  titleText={filtered ? "No event matches" : "No events in this period"}
                  headingLevel="h2"
                  variant="sm"
                >
                  <EmptyStateBody>
                    {filtered ? (
                      <Button variant="link" isInline onClick={clearFilters}>
                        Clear the filters
                      </Button>
                    ) : (
                      range !== "all" && (
                        <Button variant="link" isInline onClick={() => update({ range: "all" })}>
                          Show all time
                        </Button>
                      )
                    )}
                  </EmptyStateBody>
                </EmptyState>
              )}
            </div>
            {data && (
              <TableFooter
                total={data.total}
                page={page}
                perPage={perPage}
                onPage={(n) => update({ page: n === 1 ? null : String(n) })}
                onPerPage={(n) =>
                  update({ rows: n === DEFAULT_PER_PAGE ? null : String(n), page: null })
                }
                notes="Secrets and passwords appear only as set or changed"
              />
            )}
          </div>
          {selected && <EventDetails e={selected} onClose={() => select(null)} />}
        </div>
      </PageSection>
    </>
  );
}
