import { Fragment, useEffect, useState } from "react";
import {
  Alert, Button, Content, Flex, FormSelect, FormSelectOption, Label, PageSection, Switch, Title, Tooltip,
} from "@patternfly/react-core";
import { ExpandableRowContent, Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api, shortCommit } from "../api";
import { formatTime } from "../components/format";
import { ConfirmModal } from "../components/ConfirmModal";
import { useLoad } from "../components/useLoad";

/** docs: design/workers.md */
interface Component { name: string; status: "ok" | "warning" | "down" | "off"; details: Record<string, unknown> }
interface Copy {
  project_id: string; project_name: string; status: "copying" | "ok" | "failed" | "missing"; source: string | null;
  as_of: string | null; error: string | null; updated_at: string;
}
interface Worker {
  id: string; name: string; role: "all" | "syncs" | "playbooks"; source: string | null; version: string | null;
  running: number; state: "online" | "down" | "disabled"; online: boolean; down_reason: string | null;
  self_heal: boolean; self_heal_minutes: number; resync_requested_at: string | null; registered_at: string;
  last_seen_at: string; copies: Copy[];
}
interface Topology { api: Component[]; database: Component; valkey: Component; grafana: Component; workers: Worker[] }

type Health = "ok" | "warning" | "down" | "off";
const COLOR: Record<Health, string> = {
  ok: "var(--pf-t--global--color--status--success--default)",
  warning: "var(--pf-t--global--color--status--warning--default)",
  down: "var(--pf-t--global--color--status--danger--default)",
  off: "var(--pf-t--global--border--color--default)",
};
const LABEL: Record<Health, "green" | "orange" | "red" | "grey"> = { ok: "green", warning: "orange", down: "red", off: "grey" };

function workerHealth(w: Worker): Health {
  if (!w.online || w.state === "down") return "down";
  if (w.state === "disabled") return "off";
  return w.copies.some((c) => c.status === "copying") ? "warning" : "ok";
}

function workerStatus(w: Worker): string {
  if (!w.online) return "offline";
  return w.state;
}

const ROLE = { all: "syncs and playbooks", syncs: "syncs", playbooks: "playbooks" };

function bytes(n: unknown): string {
  const v = Number(n);
  if (!Number.isFinite(v)) return "–";
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let i = 0, x = v;
  while (x >= 1024 && i < units.length - 1) { x /= 1024; i++; }
  return `${x.toFixed(i ? 1 : 0)} ${units[i]}`;
}

interface Box { id: string; title: string; sub: string; health: Health; x: number; y: number }

/** Components in three rows (API instances; PostgreSQL, Valkey, Grafana; workers), lines for who talks to whom,
 * dashed lines from copying workers to the worker they copy from. */
function Diagram({ t }: { t: Topology }) {
  const W = 180, H = 56, gap = 24;
  const rowWidth = (n: number) => n * W + (n - 1) * gap;
  const workers = t.workers;
  const width = Math.max(rowWidth(Math.max(t.api.length, 1)), rowWidth(3), rowWidth(Math.max(workers.length, 1))) + 40;
  const place = <T,>(items: T[], f: (item: T, x: number) => Box): Box[] => {
    const start = (width - rowWidth(items.length)) / 2;
    return items.map((it, i) => f(it, start + i * (W + gap)));
  };
  const apis = place(t.api.length ? t.api : [null], (a, x) => a
    ? { id: `api:${a.name}`, title: "API", sub: String(a.details.host ?? a.name), health: a.status, x, y: 20 }
    : { id: "api:none", title: "API", sub: "no instance", health: "down", x, y: 20 });
  const services = place([t.database, t.valkey, t.grafana], (c, x) =>
    ({ id: c.name, title: c.name, sub: c.status === "off" ? "not configured" : String(c.details.version ?? c.status), health: c.status, x, y: 130 }));
  const ws = place(workers.length ? workers : [null], (w, x) => w
    ? { id: `worker:${w.name}`, title: w.name, sub: `${ROLE[w.role]} · ${workerStatus(w)}`, health: workerHealth(w), x, y: 240 }
    : { id: "worker:none", title: "Workers", sub: "none registered", health: "down", x, y: 240 });
  const byId = Object.fromEntries([...apis, ...services, ...ws].map((b) => [b.id, b]));
  const lines: { from: Box; to: Box; dashed?: boolean }[] = [];
  for (const a of apis) for (const sv of services) if (sv.health !== "off") lines.push({ from: a, to: sv });
  const valkey = byId[t.valkey.name];
  for (const w of ws) if (valkey) lines.push({ from: w, to: valkey });
  const sources = workers.filter((w) => w.source);
  for (const w of workers.filter((x) => x.role === "playbooks")) {
    const from = byId[`worker:${w.name}`];
    for (const src of sources) {
      const to = byId[`worker:${src.name}`];
      if (from && to) lines.push({ from, to, dashed: true });
    }
  }
  const center = (b: Box) => ({ x: b.x + W / 2, y: b.y + H / 2 });
  return (
    <svg viewBox={`0 0 ${width} ${240 + H + 20}`} role="img" aria-label="Topology diagram" className="sindri-topology">
      {lines.map((l, i) => {
        const a = center(l.from), b = center(l.to);
        if (l.dashed) {
          // Under the worker row, so it doesn't cross the boxes.
          const yb = l.from.y + H + 12;
          return <path key={i} d={`M ${a.x} ${l.from.y + H} V ${yb} H ${b.x} V ${l.to.y + H}`} fill="none"
            stroke="var(--pf-t--global--text--color--subtle)" strokeDasharray="4 3" />;
        }
        return <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="var(--pf-t--global--border--color--default)" />;
      })}
      {[...apis, ...services, ...ws].map((b) => (
        <g key={b.id}>
          <rect x={b.x} y={b.y} width={W} height={H} rx={8} fill="var(--pf-t--global--background--color--primary--default)"
            stroke={COLOR[b.health]} strokeWidth={2} />
          <circle cx={b.x + 14} cy={b.y + 18} r={5} fill={COLOR[b.health]} />
          <text x={b.x + 26} y={b.y + 22} className="sindri-topology-title">{b.title.length > 20 ? `${b.title.slice(0, 19)}…` : b.title}</text>
          <text x={b.x + 14} y={b.y + 42} className="sindri-topology-sub">{b.sub.length > 26 ? `${b.sub.slice(0, 25)}…` : b.sub}</text>
        </g>
      ))}
    </svg>
  );
}

function details(c: Component): string {
  const d = c.details;
  if (d.error) return String(d.error);
  switch (c.name) {
    case "PostgreSQL":
      return `${d.version} · ${bytes(d.size_bytes)} · ${d.connections} of ${d.max_connections} connections`;
    case "Valkey": {
      const queues = Object.entries((d.worker_queues ?? {}) as Record<string, number>).map(([k, v]) => `${k}: ${v}`).join(", ");
      return `${d.version} · ${bytes(d.used_memory)} · ${d.connected_clients} clients · events ${d.events}${queues ? ` · queues ${queues}` : ""}`;
    }
    case "Grafana":
      if (!d.configured) return "not configured (SINDRI_GRAFANA_URL)";
      return [d.last_sync ? `last sync ${formatTime(String(d.last_sync))}` : "not synced yet", d.sync_error && `sync error: ${d.sync_error}`]
        .filter(Boolean).join(" · ");
    default: {
      const threads = Object.keys((d.threads ?? {}) as Record<string, boolean>).length;
      const stopped = (d.stopped_threads as string[] | undefined) ?? [];
      return `${d.host} · ${d.version} · since ${formatTime(String(d.started_at))} · ${threads} threads${stopped.length ? `, stopped: ${stopped.join(", ")}` : ""}`;
    }
  }
}

function WorkerActions({ w, onDone, onError }: { w: Worker; onDone: () => void; onError: (e: string) => void }) {
  const [forgetting, setForgetting] = useState(false);
  async function act(f: () => Promise<unknown>) {
    try {
      await f();
      onDone();
    } catch (e) {
      onError(e instanceof Error ? e.message : String(e));
    }
  }
  return (
    <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }} flexWrap={{ default: "nowrap" }}>
      {w.role === "playbooks" && (
        <Tooltip content="Copy every project again; a down worker is online again once all copies work.">
          <Button variant="link" isInline isDisabled={Boolean(w.resync_requested_at)}
            onClick={() => void act(() => api.post(`/workers/${w.id}/resync`, {}))}>
            {w.resync_requested_at ? "Resync requested" : "Resync"}
          </Button>
        </Tooltip>
      )}
      <Button variant="link" isInline onClick={() => void act(() => api.patch(`/workers/${w.id}`, { enabled: w.state === "disabled" }))}>
        {w.state === "disabled" ? "Enable" : "Disable"}
      </Button>
      {!w.online && (
        <Button variant="link" isInline isDanger onClick={() => setForgetting(true)}>Remove</Button>
      )}
      {forgetting && (
        <ConfirmModal title={`Remove worker ${w.name}?`} confirm="Remove worker"
          action={() => api.delete(`/workers/${w.id}`)} onClose={() => setForgetting(false)}
          onDone={() => { setForgetting(false); onDone(); }}>
          It's offline. Sindri forgets it; it registers again if it comes back.
        </ConfirmModal>
      )}
    </Flex>
  );
}

function SelfHeal({ w, onDone, onError }: { w: Worker; onDone: () => void; onError: (e: string) => void }) {
  async function save(body: Record<string, unknown>) {
    try {
      await api.patch(`/workers/${w.id}`, body);
      onDone();
    } catch (e) {
      onError(e instanceof Error ? e.message : String(e));
    }
  }
  if (w.role !== "playbooks") return <span className="sindri-muted">–</span>;
  return (
    <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }} flexWrap={{ default: "nowrap" }}>
      <Switch id={`heal-${w.id}`} aria-label={`Self-healing for ${w.name}`} isChecked={w.self_heal}
        onChange={(_e, v) => void save({ self_heal: v })} />
      <FormSelect id={`heal-min-${w.id}`} aria-label="Retry every" value={String(w.self_heal_minutes)}
        isDisabled={!w.self_heal} onChange={(_e, v) => void save({ self_heal_minutes: Number(v) })}>
        {[1, 2, 5, 10, 15, 30, 60].map((m) => <FormSelectOption key={m} value={String(m)} label={`every ${m} min`} />)}
      </FormSelect>
    </Flex>
  );
}

export function TopologyPage() {
  const topo = useLoad((s) => api.get<Topology>("/topology", s), []);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const { reload } = topo;
  useEffect(() => {
    const timer = setInterval(reload, 5000);
    return () => clearInterval(timer);
  }, [reload]);
  const t = topo.data;
  const components = t ? [...t.api.map((a) => ({ ...a, label: `API ${a.details.host ?? a.name}` })),
    ...[t.database, t.valkey, t.grafana].map((c) => ({ ...c, label: c.name }))] : [];

  return (
    <>
      <PageSection>
        <Title headingLevel="h1">Topology</Title>
        <Content component="p" className="sindri-muted">
          Every component of this Sindri and its state, refreshed every 5 seconds. Dashed lines: workers copying the sync worker's projects.
        </Content>
      </PageSection>
      <PageSection>
        {(topo.error || error) && <Alert variant="danger" isInline title={topo.error ?? error} />}
        {t && <Diagram t={t} />}
      </PageSection>
      {t && (
        <PageSection>
          <Title headingLevel="h2">Components</Title>
          <div className="sindri-panel">
            <Table aria-label="Components" variant="compact">
              <Thead><Tr><Th>Component</Th><Th>State</Th><Th>Details</Th></Tr></Thead>
              <Tbody>
                {components.map((c) => (
                  <Tr key={c.label}>
                    <Td dataLabel="Component">{c.label}</Td>
                    <Td dataLabel="State"><Label isCompact color={LABEL[c.status]}>{c.status}</Label></Td>
                    <Td dataLabel="Details">{details(c)}</Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          </div>
        </PageSection>
      )}
      {t && (
        <PageSection isFilled>
          <Title headingLevel="h2">Workers</Title>
          {!t.workers.length ? <p className="sindri-muted">No worker has registered yet.</p> : (
            <div className="sindri-panel">
              <Table aria-label="Workers" variant="compact">
                <Thead>
                  <Tr>
                    <Th screenReaderText="Copies" /><Th>Worker</Th><Th>Takes</Th><Th>State</Th><Th>Last heartbeat</Th>
                    <Th>Running</Th><Th>Version</Th><Th>Self-healing</Th><Th screenReaderText="Actions" />
                  </Tr>
                </Thead>
                {t.workers.map((w, i) => {
                  const expanded = open.has(w.id);
                  const failed = w.copies.filter((c) => c.status === "failed").length;
                  return (
                    <Tbody key={w.id} isExpanded={expanded}>
                      <Tr>
                        <Td expand={w.copies.length ? {
                          rowIndex: i, isExpanded: expanded,
                          onToggle: () => setOpen((o) => { const n = new Set(o); if (n.has(w.id)) n.delete(w.id); else n.add(w.id); return n; }),
                        } : undefined} />
                        <Td dataLabel="Worker">
                          {w.name}
                          {w.source && <div className="sindri-muted sindri-mono">source {w.source}</div>}
                        </Td>
                        <Td dataLabel="Takes">{ROLE[w.role]}</Td>
                        <Td dataLabel="State">
                          <Label isCompact color={LABEL[workerHealth(w)]}>{workerStatus(w)}</Label>
                          {w.down_reason && w.state === "down" && <div className="sindri-muted">{w.down_reason}</div>}
                          {w.role === "playbooks" && (
                            <div className="sindri-muted">{w.copies.length} copies{failed ? `, ${failed} failed` : ""}</div>
                          )}
                        </Td>
                        <Td dataLabel="Last heartbeat">{formatTime(w.last_seen_at)}</Td>
                        <Td dataLabel="Running">{w.running}</Td>
                        <Td dataLabel="Version">{w.version ?? "–"}</Td>
                        <Td dataLabel="Self-healing"><SelfHeal w={w} onDone={reload} onError={setError} /></Td>
                        <Td dataLabel="Actions" isActionCell><WorkerActions w={w} onDone={reload} onError={setError} /></Td>
                      </Tr>
                      {w.copies.length > 0 && (
                        <Tr isExpanded={expanded}>
                          <Td colSpan={9}>
                            <ExpandableRowContent>
                              <Table aria-label={`Copies of ${w.name}`} variant="compact" borders={false}>
                                <Thead><Tr><Th>Project</Th><Th>Copy</Th><Th>As of</Th><Th>Source</Th><Th>Error</Th></Tr></Thead>
                                <Tbody>
                                  {w.copies.map((c) => (
                                    <Fragment key={c.project_id}>
                                      <Tr>
                                        <Td dataLabel="Project">{c.project_name || shortCommit(c.project_id)}</Td>
                                        <Td dataLabel="Copy">
                                          <Label isCompact color={{ ok: "green", failed: "red", missing: "orange", copying: "blue" }[c.status] as "green"}>
                                            {c.status === "missing" ? "not on the source" : c.status}
                                          </Label>
                                        </Td>
                                        <Td dataLabel="As of">{c.as_of ? formatTime(c.as_of) : "–"}</Td>
                                        <Td dataLabel="Source" className="sindri-mono">{c.source ?? "–"}</Td>
                                        <Td dataLabel="Error">{c.error ?? ""}</Td>
                                      </Tr>
                                    </Fragment>
                                  ))}
                                </Tbody>
                              </Table>
                            </ExpandableRowContent>
                          </Td>
                        </Tr>
                      )}
                    </Tbody>
                  );
                })}
              </Table>
            </div>
          )}
        </PageSection>
      )}
    </>
  );
}
