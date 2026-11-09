import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import {
  Alert, Button, Dropdown, DropdownItem, DropdownList, EmptyState, EmptyStateBody, Flex, Label, MenuToggle,
  PageSection, Pagination, SearchInput, Select, SelectList, SelectOption, Title, Toolbar, ToolbarContent,
  ToolbarGroup, ToolbarItem, Tooltip,
} from "@patternfly/react-core";
import { ExpandableRowContent, Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import CalendarAltIcon from "@patternfly/react-icons/dist/esm/icons/calendar-alt-icon";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/check-circle-icon";
import CogIcon from "@patternfly/react-icons/dist/esm/icons/cog-icon";
import DownloadIcon from "@patternfly/react-icons/dist/esm/icons/download-icon";
import ExclamationTriangleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-triangle-icon";
import UserIcon from "@patternfly/react-icons/dist/esm/icons/user-icon";
import UserSecretIcon from "@patternfly/react-icons/dist/esm/icons/user-secret-icon";
import { api, download, type AuditCheck, type AuditEntry, type AuditPage, type User } from "../api";
import { FilterSelect } from "../components/FilterSelect";
import { ChoiceFilter } from "../components/Permissions";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { useOrg } from "../org";
import { formatStart } from "./JobRuns";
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
const PER_PAGE = [20, 50, 100];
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

export const OBJECT_TYPES: Record<string, string> = {
  organization: "Organization", team: "Team", user_group: "Group", grant: "Access", user: "User",
  credential: "Credential", gateway: "Gateway", inventory: "Inventory", host: "Host",
  inventory_group: "Inventory group", project: "Project", webhook_secret: "Webhook secret", folder: "Folder",
  template: "Template", worker: "Worker", job: "Job",
};
const typeLabel = (t: string) => OBJECT_TYPES[t] ?? t;

const VERBS: Record<string, string> = {
  created: "Created", updated: "Changed", deleted: "Deleted", launched: "Launched", relaunched: "Relaunched",
  synced: "Synced", canceled: "Canceled", certificate_issued: "Certificate issued", member_added: "Member added",
  member_removed: "Member removed",
};
const SESSION_VERBS: Record<string, string> = { created: "Signed in", ended: "Signed out", failed: "Sign-in failed" };

/** "Changed", "Signed in", …: what happened, in words. */
export function actionLabel(action: string): string {
  const [type, verb = ""] = action.split(".", 2) as [string, string?];
  if (type === "session") return SESSION_VERBS[verb] ?? action;
  return VERBS[verb] ?? verb.replace(/_/g, " ");
}

/** Where an entry's object is shown in Sindri, if it still has a page. */
export function objectLink(e: AuditEntry): string | null {
  if (!e.object_id || e.action.endsWith(".deleted")) return null;
  switch (e.object_type) {
    case "project": return `/projects/${e.object_id}`;
    case "inventory": return `/inventories/${e.object_id}`;
    case "host": return e.parent_id ? `/inventories/${e.parent_id}/hosts/${e.object_id}` : null;
    case "inventory_group": return e.parent_id ? `/inventories/${e.parent_id}` : null;
    case "job": return `/jobs/${e.object_id}`;
    case "webhook_secret": return e.parent_id ? `/projects/${e.parent_id}?tab=permissions` : null;
    case "grant": return e.parent_type === "project" && e.parent_id ? `/projects/${e.parent_id}?tab=permissions` : null;
    default: return null;
  }
}

const show = (v: unknown): string =>
  v === null || v === undefined || v === "" ? "–" : typeof v === "string" ? v : JSON.stringify(v);

/** One line about what changed: "description, branch", "Wrong username or password", "#1847". */
export function changeSummary(e: AuditEntry): string {
  const c = e.changes;
  if (typeof c.reason === "string") return c.reason.charAt(0).toUpperCase() + c.reason.slice(1);
  if (typeof c.user === "string") return c.user;
  if (typeof c.job === "number") return `#${c.job}${typeof c.trigger === "string" && c.trigger !== "manual" ? ` · ${c.trigger}` : ""}`;
  const keys = Object.keys(c);
  if (e.action.endsWith(".updated")) return keys.join(", ");
  return keys.length ? `${keys.length} field${keys.length === 1 ? "" : "s"}` : "";
}

/** Old and new value, or the value. */
function isChange(v: unknown): v is { old: unknown; new: unknown } {
  return typeof v === "object" && v !== null && "old" in v && "new" in v;
}

function Actor({ e }: { e: AuditEntry }) {
  const icon = e.actor_type === "user" ? <UserIcon /> : e.actor_type === "system" ? <CogIcon /> : <UserSecretIcon />;
  const title = e.actor_type === "system" ? "Sindri itself" : e.actor_type === "anonymous" ? "Not signed in" : "User";
  return (
    <span className="sindri-audit-actor">
      <span aria-label={title} title={title}>{icon}</span>
      <span>{e.actor_name}</span>
    </span>
  );
}

function Details({ e }: { e: AuditEntry }) {
  const entries = Object.entries(e.changes);
  const updated = entries.some(([, v]) => isChange(v));
  return (
    <div className="sindri-audit-details">
      {entries.length > 0 && (
        <table className="sindri-audit-changes" aria-label="Changes">
          <thead>
            <tr><th>Field</th>{updated ? <><th>Before</th><th>After</th></> : <th>Value</th>}</tr>
          </thead>
          <tbody>
            {entries.map(([k, v]) => (
              <tr key={k}>
                <th scope="row">{k}</th>
                {isChange(v) ? <><td><code>{show(v.old)}</code></td><td><code>{show(v.new)}</code></td></>
                  : <td colSpan={updated ? 2 : 1}><code>{show(v)}</code></td>}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <dl className="sindri-audit-request">
        <div><dt>When</dt><dd>{new Date(e.time).toLocaleString()}</dd></div>
        <div><dt>From</dt><dd>{e.source ?? "–"}{e.forwarded_for ? ` (forwarded for ${e.forwarded_for})` : ""}</dd></div>
        <div><dt>Client</dt><dd>{e.user_agent ?? "–"}</dd></div>
        <div><dt>Request</dt><dd><code>{e.request_id ?? "–"}</code></dd></div>
        <div><dt>Entry</dt><dd>#{e.id}</dd></div>
      </dl>
    </div>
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
      {r?.ok && (
        <Label color="green" icon={<CheckCircleIcon />}>Intact · {r.entries.toLocaleString()} entries checked</Label>
      )}
      {r && !r.ok && (
        <Label color="red" icon={<ExclamationTriangleIcon />}>
          Entry #{r.broken_at} doesn't fit: {r.reason}
        </Label>
      )}
      {state.error && <Label color="red">{state.error}</Label>}
      <Tooltip content="Checks that no entry was changed, removed or put in between, by the hash chain over all entries.">
        <Button variant="link" isInline onClick={() => void check()} isLoading={state.busy} isDisabled={state.busy}>
          {r ? "Check again" : "Check integrity"}
        </Button>
      </Tooltip>
    </Flex>
  );
}

/** The audit log: every change in Sindri, who made it and when. System admins see everything, organization
 * admins their organizations' entries. Filters live in the URL. */
export function AuditLogPage({ me }: { me: User }) {
  const { orgs } = useOrg();
  const [params, setParams] = useSearchParams();
  const range = (RANGES.some((r) => r.key === params.get("range")) ? params.get("range") : "7d") as RangeKey;
  const kinds = params.getAll("kind").filter((k) => KINDS.some((x) => x.value === k));
  const types = params.getAll("type");
  const org = params.get("organization") ?? "all";
  const q = params.get("q") ?? "";
  const page = Math.max(1, Number(params.get("page")) || 1);
  const perPage = PER_PAGE.includes(Number(params.get("rows"))) ? Number(params.get("rows")) : 50;
  const [search, setSearch] = useState(q);
  const [now] = useState(() => Math.floor(Date.now() / 60e3) * 60e3);
  const [open, setOpen] = useState<Set<number>>(new Set());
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
      if (!("page" in changes)) next.delete("page");
      return next;
    }, { replace: true });
  }
  useEffect(() => {
    if (search === q) return;
    const t = setTimeout(() => update({ q: search || null }), 300);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  const query = useMemo(() => {
    const qs = new URLSearchParams();
    const r = RANGES.find((x) => x.key === range)!;
    if (r.ms) qs.set("start", new Date(now - r.ms).toISOString());
    for (const k of kinds) for (const a of KINDS.find((x) => x.value === k)!.actions) qs.append("action", a);
    for (const t of types) qs.append("object_type", t);
    if (org !== "all") qs.set("organization", org);
    if (q) qs.set("q", q);
    return qs.toString();
  }, [range, now, kinds.join(), types.join(), org, q]); // eslint-disable-line react-hooks/exhaustive-deps
  const log = useLoad((s) => api.get<AuditPage>(`/audit?${query}&limit=${perPage}&offset=${(page - 1) * perPage}`, s),
    [query, page, perPage]);
  const data = log.data;
  const items = data?.items ?? [];
  const filtered = !!(kinds.length || types.length || org !== "all" || q);
  const clearFilters = () => { setSearch(""); update({ kind: null, type: null, organization: null, q: null }); };
  const toggle = (id: number) => setOpen((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });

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
    actions: { o: (i) => { const e = items[i]; if (e) toggle(e.id); } },
    help: [{ keys: ["Enter", "o"], label: "Show or hide the details" }],
  });

  const orgName = (id: string | null) => (id ? orgs.find((o) => o.id === id)?.name ?? "–" : "–");
  const orgOptions = [
    { value: "all", label: me.is_admin ? "All" : "All of mine" },
    ...(me.is_admin ? [{ value: "none", label: "None (users, sign-ins)" }] : []),
    ...orgs.filter((o) => me.is_admin || o.access.includes("admin")).map((o) => ({ value: o.id, label: o.name })),
  ];
  const typeOptions = [...new Set([...(data?.object_types ?? []), ...types])].map((t) => ({ value: t, label: typeLabel(t) }));

  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}
          flexWrap={{ default: "wrap" }} gap={{ default: "gapMd" }}>
          <div>
            <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapSm" }}>
              <Title headingLevel="h1">Audit log</Title>
              {data && <span className="sindri-count-chip" aria-label={`${data.total} entries`}>{data.total.toLocaleString()}</span>}
            </Flex>
            <p className="sindri-muted">
              Every change in Sindri, who made it and when. Entries can't be changed or removed.
            </p>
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
                <MenuToggle ref={ref} icon={<DownloadIcon />} onClick={() => setExportOpen((o) => !o)} isExpanded={exportOpen}
                  isDisabled={!data?.total}>
                  Export
                </MenuToggle>
              )}>
              <DropdownList>
                <DropdownItem onClick={() => void exportAs("csv")} description="For spreadsheets">CSV</DropdownItem>
                <DropdownItem onClick={() => void exportAs("jsonl")} description="Every field, as SIEMs read it">JSON lines</DropdownItem>
              </DropdownList>
            </Dropdown>
          </Flex>
        </Flex>
      </PageSection>
      <PageSection isFilled>
        {(log.error || error) && <Alert variant="danger" isInline isPlain title={log.error ?? error} className="pf-v6-u-mb-md" />}
        <div className="sindri-panel">
          <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
            <ToolbarContent>
              <ToolbarItem>
                <SearchInput aria-label="Find in the audit log" placeholder="Find by object, user or action" value={search}
                  onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} style={{ minWidth: "18rem" }} />
              </ToolbarItem>
              <ToolbarGroup variant="filter-group">
                <FilterSelect category="Action" options={KINDS} chosen={kinds} onChange={(v) => update({ kind: v })} />
                <FilterSelect category="Object" options={typeOptions} chosen={types} onChange={(v) => update({ type: v })} />
                {orgOptions.length > 2 && (
                  <ToolbarItem>
                    <ChoiceFilter label="Organization" value={org} options={orgOptions}
                      onChange={(v) => update({ organization: v === "all" ? null : v })} />
                  </ToolbarItem>
                )}
              </ToolbarGroup>
            </ToolbarContent>
          </Toolbar>
          <Table aria-label="Audit log" variant="compact" className="sindri-audit-table">
            <Thead>
              <Tr>
                <Th screenReaderText="Details" />
                <Th>Time</Th>
                <Th>Who</Th>
                <Th>Action</Th>
                <Th>Object</Th>
                <Th>Changes</Th>
                {orgs.length > 1 && <Th>Organization</Th>}
              </Tr>
            </Thead>
            {items.map((e, i) => {
              const expanded = open.has(e.id);
              const link = objectLink(e);
              const failed = e.action === "session.failed";
              return (
                <Tbody key={e.id} isExpanded={expanded}>
                  <Tr className={failed ? "sindri-row-failed" : undefined}>
                    <Td expand={{ rowIndex: i, isExpanded: expanded, onToggle: () => toggle(e.id), expandId: `audit-${e.id}` }} />
                    <Td dataLabel="Time" className="sindri-audit-time">
                      <Tooltip content={new Date(e.time).toLocaleString()}><span>{formatStart(e.time)}</span></Tooltip>
                    </Td>
                    <Td dataLabel="Who"><Actor e={e} /></Td>
                    <Td dataLabel="Action" className={failed ? "sindri-danger-text" : undefined}>{actionLabel(e.action)}</Td>
                    <Td dataLabel="Object">
                      <span className="sindri-audit-type">{typeLabel(e.object_type)}</span>{" "}
                      {link ? <Link to={link} className="sindri-audit-object">{e.object_name}</Link>
                        : <span className="sindri-audit-object">{e.object_name}</span>}
                    </Td>
                    <Td dataLabel="Changes" className="sindri-audit-summary">{changeSummary(e)}</Td>
                    {orgs.length > 1 && <Td dataLabel="Organization">{orgName(e.organization_id)}</Td>}
                  </Tr>
                  <Tr isExpanded={expanded}>
                    <Td colSpan={orgs.length > 1 ? 7 : 6}>
                      {expanded && <ExpandableRowContent><Details e={e} /></ExpandableRowContent>}
                    </Td>
                  </Tr>
                </Tbody>
              );
            })}
          </Table>
          {data && !items.length && (
            <EmptyState titleText={filtered ? "No entry matches" : "No entries in this period"} headingLevel="h2" variant="sm">
              <EmptyStateBody>
                {filtered ? <Button variant="link" isInline onClick={clearFilters}>Clear the filters</Button>
                  : range !== "all" && <Button variant="link" isInline onClick={() => update({ range: "all" })}>Show all time</Button>}
              </EmptyStateBody>
            </EmptyState>
          )}
        </div>
        <Flex className="sindri-audit-footer" justifyContent={{ default: "justifyContentSpaceBetween" }}
          alignItems={{ default: "alignItemsCenter" }} flexWrap={{ default: "wrap" }} gap={{ default: "gapMd" }}>
          <div className="sindri-muted sindri-small">
            Times shown in {TIME_ZONE} · Secrets and passwords appear only as set or changed · {keysHelp.hint}
          </div>
          {data && data.total > 0 && (
            <Pagination itemCount={data.total} perPage={perPage} page={page} perPageOptions={PER_PAGE.map((n) => ({ title: String(n), value: n }))}
              onSetPage={(_e, p) => update({ page: p === 1 ? null : String(p) })}
              onPerPageSelect={(_e, n) => update({ rows: n === 50 ? null : String(n) })} isCompact />
          )}
        </Flex>
        {keysHelp.dialog}
      </PageSection>
    </>
  );
}

