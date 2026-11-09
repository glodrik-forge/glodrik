import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import {
  Alert, Button, Dropdown, DropdownItem, DropdownList, EmptyState, EmptyStateBody, Flex, Label, MenuToggle,
  MenuToggleAction, PageSection, SearchInput, Select, SelectList, SelectOption, Title, Toolbar, ToolbarContent,
  ToolbarFilter, ToolbarGroup, ToolbarItem, Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import CalendarAltIcon from "@patternfly/react-icons/dist/esm/icons/calendar-alt-icon";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/check-circle-icon";
import AngleRightIcon from "@patternfly/react-icons/dist/esm/icons/angle-right-icon";
import CogIcon from "@patternfly/react-icons/dist/esm/icons/cog-icon";
import DownloadIcon from "@patternfly/react-icons/dist/esm/icons/download-icon";
import ExclamationTriangleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-triangle-icon";
import UserIcon from "@patternfly/react-icons/dist/esm/icons/user-icon";
import UserSecretIcon from "@patternfly/react-icons/dist/esm/icons/user-secret-icon";
import {
  api, download, type AuditActivity, type AuditCheck, type AuditEntry, type AuditPage, type User,
} from "../api";
import { actorKind, eventResource, eventTitle, typeLabel } from "../audit";
import { EventDetails, Result } from "../components/EventDetails";
import { FilterSelect } from "../components/FilterSelect";
import { Pager } from "../components/Pager";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { useOrg } from "../org";
import "./audit-log.css";

const DAY = 864e5;
const RANGES = [
  { key: "24h", label: "Last 24 hours", ms: DAY },
  { key: "7d", label: "Last 7 days", ms: 7 * DAY },
  { key: "30d", label: "Last 30 days", ms: 30 * DAY },
  { key: "90d", label: "Last 90 days", ms: 90 * DAY },
  { key: "all", label: "All time", ms: 0 },
] as const;
type RangeKey = (typeof RANGES)[number]["key"];
const PER_PAGE = 20;
const TIME_ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;

/** The action filter's choices and the API's action values they stand for. */
const KINDS: { value: string; label: string; actions: string[] }[] = [
  { value: "created", label: "Created", actions: ["*.created"] },
  { value: "changed", label: "Changed", actions: ["*.updated"] },
  { value: "deleted", label: "Deleted", actions: ["*.deleted"] },
  { value: "access", label: "Access and members", actions: ["grant.", "user_group.member_added", "user_group.member_removed"] },
  { value: "runs", label: "Launches, syncs and cancels",
    actions: ["template.launched", "job.relaunched", "project.synced", "job.canceled", "job.certificate_issued"] },
  { value: "sessions", label: "Sign-ins", actions: ["session."] },
];
const RESULTS = [{ value: "success", label: "Success" }, { value: "failed", label: "Failed" }];

/** The chart's categories, as the API counts them. */
const CATEGORIES = [
  { key: "configuration", label: "Configuration" },
  { key: "access", label: "Access" },
  { key: "authentication", label: "Authentication" },
  { key: "runs", label: "Runs" },
] as const;
type Counts = Record<(typeof CATEGORIES)[number]["key"], number>;

const dayKey = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60e3).toISOString().slice(0, 10);
const dayLabel = (key: string) => new Date(`${key}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

/** Entries per day and category, as stacked bars; more than six weeks go by week. */
function ActivityChart({ activity, start }: { activity?: AuditActivity; start: number | null }) {
  const bars = useMemo(() => {
    const byDay = new Map((activity?.days ?? []).map((d) => [d.day, d]));
    const first = start !== null ? new Date(start) : activity?.days[0] ? new Date(`${activity.days[0].day}T12:00:00`) : new Date();
    const days: { key: string; counts: Counts }[] = [];
    const today = dayKey(new Date());
    for (let t = new Date(first.getFullYear(), first.getMonth(), first.getDate(), 12).getTime(); dayKey(new Date(t)) <= today; t += DAY) {
      const key = dayKey(new Date(t));
      const d = byDay.get(key);
      days.push({ key, counts: { configuration: d?.configuration ?? 0, access: d?.access ?? 0,
                                 authentication: d?.authentication ?? 0, runs: d?.runs ?? 0 } });
    }
    if (days.length <= 42) return days.map((d) => ({ ...d, label: dayLabel(d.key), title: dayLabel(d.key) }));
    const weeks: { key: string; counts: Counts; label: string; title: string }[] = [];
    for (let i = 0; i < days.length; i += 7) {
      const chunk = days.slice(i, i + 7);
      const counts = { configuration: 0, access: 0, authentication: 0, runs: 0 };
      for (const d of chunk) for (const c of CATEGORIES) counts[c.key] += d.counts[c.key];
      weeks.push({ key: chunk[0]!.key, counts, label: dayLabel(chunk[0]!.key),
                   title: `${dayLabel(chunk[0]!.key)} – ${dayLabel(chunk[chunk.length - 1]!.key)}` });
    }
    return weeks;
  }, [activity, start]);
  const totals = CATEGORIES.map((c) => ({ ...c, n: bars.reduce((sum, b) => sum + b.counts[c.key], 0) }));
  const total = totals.reduce((s, c) => s + c.n, 0);
  const max = Math.max(1, ...bars.map((b) => CATEGORIES.reduce((s, c) => s + b.counts[c.key], 0)));
  const step = max <= 5 ? 1 : Math.ceil(max / 5 / 5) * 5;
  const top = Math.ceil(max / step) * step;
  const ticks = Array.from({ length: top / step + 1 }, (_, i) => top - i * step);
  const every = Math.ceil(bars.length / 10);
  return (
    <section className="sindri-panel sindri-audit-chart" aria-label="Audit activity">
      <div className="sindri-audit-chart-main">
        <Title headingLevel="h2" size="lg">Audit activity</Title>
        <div className="sindri-audit-plot">
          <div className="sindri-audit-axis" aria-hidden>{ticks.map((t) => <span key={t}>{t}</span>)}</div>
          <div className="sindri-audit-bars" role="list">
            {bars.map((b, i) => {
              const sum = CATEGORIES.reduce((s, c) => s + b.counts[c.key], 0);
              return (
                <Tooltip key={b.key} content={<div>{b.title}: {sum} event{sum === 1 ? "" : "s"}
                  {CATEGORIES.filter((c) => b.counts[c.key]).map((c) => <div key={c.key}>{c.label}: {b.counts[c.key]}</div>)}</div>}>
                  <div className="sindri-audit-bar" role="listitem" tabIndex={-1} aria-label={`${b.title}: ${sum} events`}>
                    <div className="sindri-audit-stack" style={{ height: `${(sum / top) * 100}%` }}>
                      {CATEGORIES.map((c) => b.counts[c.key] > 0 && (
                        <span key={c.key} className={`sindri-audit-seg sindri-audit-${c.key}`} style={{ flexGrow: b.counts[c.key] }} />
                      ))}
                    </div>
                    <span className="sindri-audit-day">{i % every === 0 ? b.label : ""}</span>
                  </div>
                </Tooltip>
              );
            })}
          </div>
        </div>
      </div>
      <div className="sindri-audit-legend">
        {totals.map((c) => (
          <div key={c.key}><span className={`sindri-audit-swatch sindri-audit-${c.key}`} aria-hidden /> {c.label} ({c.n})</div>
        ))}
        <div className="sindri-audit-total">Total events: {total}</div>
      </div>
    </section>
  );
}

/** System admins check the whole chain on request: it reads every entry. */
function ChainCheck() {
  const [state, setState] = useState<{ busy: boolean; result?: AuditCheck; error?: string }>({ busy: false });
  async function check() {
    setState({ busy: true });
    try {
      setState({ busy: false, result: await api.get<AuditCheck>("/audit/verify") });
    } catch (err) {
      setState({ busy: false, error: err instanceof Error ? err.message : String(err) });
    }
  }
  const r = state.result;
  return (
    <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }} className="sindri-audit-check">
      {r?.ok && <Label color="green" icon={<CheckCircleIcon />}>Intact · {r.entries.toLocaleString()} entries checked</Label>}
      {r && !r.ok && <Label color="red" icon={<ExclamationTriangleIcon />}>Entry #{r.broken_at} doesn't fit: {r.reason}</Label>}
      {state.error && <Label color="red">{state.error}</Label>}
      <Tooltip content="Checks that no entry was changed, removed or put in between, by the hash chain over all entries.">
        <Button variant="link" isInline onClick={() => void check()} isLoading={state.busy} isDisabled={state.busy}>
          {r ? "Check again" : "Check integrity"}
        </Button>
      </Tooltip>
    </Flex>
  );
}

function ActorCell({ e }: { e: AuditEntry }) {
  const icon = e.actor_type === "user" ? <UserIcon /> : e.actor_type === "system" ? <CogIcon /> : <UserSecretIcon />;
  return (
    <span className="sindri-audit-actor">
      <span className="sindri-audit-actor-icon" aria-hidden>{icon}</span>
      <span><strong>{e.actor_name}</strong><span className="sindri-muted sindri-small">{actorKind(e)}</span></span>
    </span>
  );
}

const formatWhen = (iso: string) => new Date(iso).toLocaleString(undefined, {
  day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit",
});

/** The audit log: every change in Sindri, who made it and when, for the organization chosen in the sidebar
 * (system admins also see users and sign-ins, which belong to none). Organization admins see their
 * organizations' entries. Filters and the entry shown live in the URL. */
export function AuditLogPage({ me }: { me: User }) {
  const { current } = useOrg();
  const [params, setParams] = useSearchParams();
  const range = (RANGES.some((r) => r.key === params.get("range")) ? params.get("range") : "7d") as RangeKey;
  const kinds = params.getAll("kind").filter((k) => KINDS.some((x) => x.value === k));
  const types = params.getAll("type");
  const actors = params.getAll("actor");
  const results = params.getAll("result").filter((o) => RESULTS.some((x) => x.value === o));
  const q = params.get("q") ?? "";
  // One object's entries and its parts', from its history ("View audit log").
  const object = params.get("object");
  const objectName = params.get("object_name") ?? object;
  const selectedId = Number(params.get("event")) || null;
  const page = Math.max(1, Number(params.get("page")) || 1);
  const [search, setSearch] = useState(q);
  const [now] = useState(() => Math.floor(Date.now() / 60e3) * 60e3);
  const [rangeOpen, setRangeOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function update(changes: Record<string, string | string[] | null>) {
    setParams((old) => {
      const next = new URLSearchParams(old);
      for (const [k, v] of Object.entries(changes)) {
        next.delete(k);
        for (const x of v === null ? [] : Array.isArray(v) ? v : [v]) if (x !== "") next.append(k, x);
      }
      if (!("page" in changes) && !("event" in changes)) next.delete("page");
      return next;
    }, { replace: true });
  }
  useEffect(() => {
    if (search === q) return;
    const t = setTimeout(() => update({ q: search || null }), 300);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  const ms = RANGES.find((x) => x.key === range)!.ms;
  const start = ms ? now - ms : null;
  const query = useMemo(() => {
    const qs = new URLSearchParams();
    if (start !== null) qs.set("start", new Date(start).toISOString());
    if (current) qs.append("organization", current.id);
    if (me.is_admin && current) qs.append("organization", "none");  // users and sign-ins belong to no organization
    for (const k of kinds) for (const a of KINDS.find((x) => x.value === k)!.actions) qs.append("action", a);
    for (const t of types) qs.append("object_type", t);
    for (const a of actors) qs.append("actor", a);
    for (const r of results) qs.append("result", r);
    if (q) qs.set("q", q);
    if (object) qs.set("object", object);
    return qs.toString();
  }, [start, current?.id, me.is_admin, kinds.join(), types.join(), actors.join(), results.join(), q, object]); // eslint-disable-line react-hooks/exhaustive-deps
  const log = useLoad((s) => api.get<AuditPage>(`/audit?${query}&limit=${PER_PAGE}&offset=${(page - 1) * PER_PAGE}`, s),
    [query, page]);
  const activity = useLoad((s) => api.get<AuditActivity>(`/audit/activity?${query}&tz=${encodeURIComponent(TIME_ZONE)}`, s), [query]);
  const data = log.data;
  const items = data?.items ?? [];
  // The entry shown: from this page, or loaded on its own (a link to it).
  const onPage = items.find((e) => e.id === selectedId);
  const single = useLoad((s) => (selectedId && !onPage ? api.get<AuditEntry>(`/audit/${selectedId}`, s) : Promise.resolve(undefined)),
    [selectedId, !!onPage]);
  const selected = onPage ?? (single.data?.id === selectedId ? single.data : undefined);
  const select = (id: number | null) => update({ event: id === null ? null : String(id) });

  const filtered = !!(kinds.length || types.length || actors.length || results.length || q || object);
  const clearFilters = () => {
    setSearch("");
    update({ kind: null, type: null, actor: null, result: null, q: null, object: null, object_name: null });
  };

  async function exportAs(format: "csv" | "jsonl") {
    setError(null);
    try {
      await download(`/audit/export?${query}&format=${format}`, `audit-log.${format}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  const keysHelp = useListKeys({
    table: "table.sindri-audit-table", search: "input[aria-label='Find in the audit log']",
    help: [{ keys: ["Enter"], label: "Show the event's details" }],
  });

  const typeOptions = [...new Set([...(data?.object_types ?? []), ...types])].map((t) => ({ value: t, label: typeLabel(t) }));
  const actorOptions = [...new Set([...(data?.actors ?? []), ...actors])].map((a) => ({ value: a, label: a }));
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / PER_PAGE));
  const where = current ? current.name : "Sindri";

  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}
          flexWrap={{ default: "wrap" }} gap={{ default: "gapMd" }}>
          <div>
            <Title headingLevel="h1">Audit log</Title>
            <p className="sindri-muted">Review changes and security events across {where}. Entries can't be changed or removed.</p>
            {me.is_admin && <ChainCheck />}
          </div>
          <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}>
            <Select isOpen={rangeOpen} onOpenChange={setRangeOpen} selected={range} popperProps={{ position: "end" }}
              onSelect={(_e, v) => { update({ range: v === "7d" ? null : String(v) }); setRangeOpen(false); }}
              toggle={(ref) => (
                <MenuToggle ref={ref} icon={<CalendarAltIcon />} onClick={() => setRangeOpen((o) => !o)} isExpanded={rangeOpen}>
                  {RANGES.find((r) => r.key === range)!.label}
                </MenuToggle>
              )}>
              <SelectList>{RANGES.map((r) => <SelectOption key={r.key} value={r.key}>{r.label}</SelectOption>)}</SelectList>
            </Select>
            <Dropdown isOpen={exportOpen} onOpenChange={setExportOpen} popperProps={{ position: "end" }}
              onSelect={() => setExportOpen(false)}
              toggle={(ref) => (
                <MenuToggle ref={ref} variant="secondary" className="sindri-audit-export" isExpanded={exportOpen}
                  onClick={() => setExportOpen((o) => !o)} isDisabled={!data?.total} aria-label="More export formats"
                  splitButtonItems={[
                    <MenuToggleAction key="csv" onClick={() => void exportAs("csv")} aria-label="Export CSV">
                      <DownloadIcon /> Export CSV
                    </MenuToggleAction>,
                  ]} />
              )}>
              <DropdownList>
                <DropdownItem onClick={() => void exportAs("jsonl")} description="Every field, as SIEMs read it">JSON lines</DropdownItem>
              </DropdownList>
            </Dropdown>
          </Flex>
        </Flex>
      </PageSection>
      <PageSection isFilled className="sindri-audit">
        {(log.error || activity.error || error) && (
          <Alert variant="danger" isInline isPlain title={log.error ?? activity.error ?? error} />
        )}
        <ActivityChart activity={activity.data} start={start} />
        <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl" className="sindri-audit-toolbar">
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput aria-label="Find in the audit log" placeholder="Search events…" value={search}
                onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} style={{ minWidth: "18rem" }} />
            </ToolbarItem>
            <ToolbarGroup variant="filter-group">
              {object && (
                <ToolbarFilter categoryName="Of" labels={[{ key: object, node: objectName }]}
                  deleteLabel={() => update({ object: null, object_name: null })}>
                  {null}
                </ToolbarFilter>
              )}
              <FilterSelect category="Actor" options={actorOptions} chosen={actors} onChange={(v) => update({ actor: v })} />
              <FilterSelect category="Action" options={KINDS} chosen={kinds} onChange={(v) => update({ kind: v })} />
              <FilterSelect category="Resource" options={typeOptions} chosen={types} onChange={(v) => update({ type: v })} />
              <FilterSelect category="Result" options={RESULTS} chosen={results} onChange={(v) => update({ result: v })} />
            </ToolbarGroup>
          </ToolbarContent>
        </Toolbar>
        <div className={selected ? "sindri-audit-split" : undefined}>
          <div className="sindri-panel sindri-audit-list">
            <Table aria-label="Audit log" variant="compact" className="sindri-audit-table">
              <Thead>
                <Tr>
                  <Th>Time</Th>
                  <Th>Actor</Th>
                  <Th>Action / resource</Th>
                  <Th className="sindri-audit-result">Result</Th>
                  <Th screenReaderText="Details" />
                </Tr>
              </Thead>
              <Tbody>
                {items.map((e) => {
                  const resource = eventResource(e);
                  const chosen = e.id === selected?.id;
                  return (
                    <Tr key={e.id} isClickable isRowSelected={chosen} onRowClick={() => select(e.id)}
                      className={chosen ? "sindri-audit-selected" : undefined}>
                      <Td dataLabel="Time" className="sindri-audit-time">{formatWhen(e.time)}</Td>
                      <Td dataLabel="Actor"><ActorCell e={e} /></Td>
                      <Td dataLabel="Action / resource">
                        <button type="button" className="sindri-audit-action" data-row-focus aria-pressed={chosen}
                          onClick={(ev) => { ev.stopPropagation(); select(e.id); }}>
                          {eventTitle(e.action)}
                        </button>
                        <div className="sindri-muted sindri-small">{resource.name} ({resource.type})</div>
                      </Td>
                      <Td dataLabel="Result" className="sindri-audit-result"><Result e={e} /></Td>
                      <Td className="sindri-audit-open"><AngleRightIcon aria-hidden /></Td>
                    </Tr>
                  );
                })}
              </Tbody>
            </Table>
            {data && !items.length && (
              <EmptyState titleText={filtered ? "No event matches" : "No events in this period"} headingLevel="h2" variant="sm">
                <EmptyStateBody>
                  {filtered ? <Button variant="link" isInline onClick={clearFilters}>Clear the filters</Button>
                    : range !== "all" && <Button variant="link" isInline onClick={() => update({ range: "all" })}>Show all time</Button>}
                </EmptyStateBody>
              </EmptyState>
            )}
            {data && data.total > 0 && (
              <footer className="sindri-audit-foot">
                <span>{(page - 1) * PER_PAGE + 1}–{Math.min(page * PER_PAGE, data.total)} of {data.total.toLocaleString()}</span>
                <span className="sindri-muted sindri-small">{TIME_ZONE}</span>
                <Pager page={page} pages={pages} onPage={(n) => update({ page: n === 1 ? null : String(n) })} />
              </footer>
            )}
          </div>
          {selected && <EventDetails e={selected} onClose={() => select(null)} />}
        </div>
        <p className="sindri-muted sindri-small sindri-audit-note">
          Secrets and passwords appear only as set or changed · {keysHelp.hint}
        </p>
        {keysHelp.dialog}
      </PageSection>
    </>
  );
}
