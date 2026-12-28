// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Administration › Topology: every part of this Glodrik and how it's doing,
// as a diagram (the frontend, API instances, PostgreSQL and Valkey, workers, their connection brokers and the
// gateways) and as lists in tabs, in the URL. Services report a heartbeat or answer the API; brokers are the
// running playbook jobs; gateways only forward SSH, so their state comes from their hosts in the last day's jobs.

import {
  Alert,
  Button,
  Checkbox,
  EmptyState,
  Flex,
  Form,
  FormGroup,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  PageSection,
  SearchInput,
  Tab,
  Tabs,
  TabTitleText,
  TextInput,
  Title,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/check-circle-icon";
import CheckIcon from "@patternfly/react-icons/dist/esm/icons/check-icon";
import CogsIcon from "@patternfly/react-icons/dist/esm/icons/cogs-icon";
import DatabaseIcon from "@patternfly/react-icons/dist/esm/icons/database-icon";
import ExchangeAltIcon from "@patternfly/react-icons/dist/esm/icons/exchange-alt-icon";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import ExclamationTriangleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-triangle-icon";
import GlobeIcon from "@patternfly/react-icons/dist/esm/icons/globe-icon";
import NetworkWiredIcon from "@patternfly/react-icons/dist/esm/icons/network-wired-icon";
import CircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-circle-icon";
import PlugIcon from "@patternfly/react-icons/dist/esm/icons/plug-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import ServerIcon from "@patternfly/react-icons/dist/esm/icons/server-icon";
import StreamIcon from "@patternfly/react-icons/dist/esm/icons/stream-icon";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { ExpandableRowContent, Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useCallback, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { api, shortCommit, type Zone } from "../api";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { CopyModal } from "../components/CopyModal";
import { FilterSelect } from "../components/FilterSelect";
import { Helper, MenuSelect } from "../components/FormCard";
import { formatAgo, formatTime } from "../components/format";
import { LiveUpdates } from "../components/LiveUpdates";
import { type PerfChoice, PerformanceCharts } from "../components/PerformanceCharts";
import { RowActions } from "../components/RowActions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useLiveRefresh } from "../components/useLiveRefresh";
import { useLoad } from "../components/useLoad";
import { gatewayDepth, gatewayTarget, groupMembers, groupsOf, reachedFrom } from "../gateways";
import { KIND_ICONS } from "../kindIcons";
import {
  jobCapacity,
  LIBRARY_MAX,
  libraryCapacity,
  PARALLEL_MAX,
  type WorkerCapacity,
  type WorkerLibrary,
} from "../library";
import { names, rollingUpdate, type VersionHost } from "../rollingUpdate";
import type { Machine, Machines } from "../updates";
import { workerHealth, workerWhy, workerWord } from "../workerState";
import { useZones, zoneName } from "./HostForm";
import { MachinesTab } from "./Machines";
import "./topology.css";
import { useSort } from "../components/useSort";

interface Component {
  name: string;
  status: Health;
  details: Record<string, unknown>;
}
interface Copy {
  project_id: string;
  project_name: string;
  status: "copying" | "ok" | "failed" | "missing";
  source: string | null;
  as_of: string | null;
  error: string | null;
  updated_at: string;
}
interface Worker {
  id: string;
  name: string;
  role: "all" | "syncs" | "playbooks";
  /** null: the main zone. Missing from an API older than the UI (during an upgrade). */
  zone_id?: string | null;
  source: string | null;
  version: string | null;
  running: number;
  state: "online" | "down" | "disabled";
  online: boolean;
  /** Missing from an API older than the UI (during an upgrade). */
  other_version?: boolean;
  down_reason: string | null;
  self_heal: boolean;
  self_heal_minutes: number;
  parallel_jobs: number | null;
  capacity: WorkerCapacity | null;
  library_jobs: number | null;
  library_threads: number | null;
  library: WorkerLibrary | null;
  resync_requested_at: string | null;
  registered_at: string;
  last_seen_at: string;
  copies: Copy[];
}
interface Broker {
  job_id: string;
  number: number;
  template_name: string;
  worker: string | null;
  started_at: string | null;
}
interface Gateway {
  id: string;
  name: string;
  /** Missing from an API older than the UI (during an upgrade). */
  kind?: "gateway" | "group";
  /** null for a gateway group: its members have them. */
  address: string | null;
  port: number | null;
  via_id: string | null;
  member_ids?: string[];
  owner: string;
  hosts: number;
  reached: number;
  unreachable: number;
  last_used_at: string | null;
  /** From the workers' checks (every 15 s); one reached through another has that one's state. */
  status: GatewayHealth;
  /** The latest check of each worker online that takes playbooks; none for one reached through another. Missing
   * from an API older than the UI (during an upgrade). */
  checks?: GatewayCheck[];
}
interface GatewayCheck {
  worker: string;
  ok: boolean;
  error: string | null;
  seconds: number | null;
  checked_at: string;
}
export interface Topology {
  /** Missing from an API older than the UI (during an upgrade). */
  api: Component[];
  frontends?: Component[];
  database: Component;
  valkey: Component;
  workers: Worker[];
  brokers: Broker[];
  gateways: Gateway[];
  /** The oldest release among the hosts, and the hosts; missing from an API older than the UI. */
  level?: string;
  hosts?: VersionHost[];
}

/** ok, warning, down; off: not in use, not configured or not checked; idle: nothing running (brokers). */
type Health = "ok" | "warning" | "down" | "off" | "idle";
type GatewayHealth = Exclude<Health, "idle">;
const REFRESH_MS = 5000;
const TABS = ["services", "machines", "workers", "zones", "brokers", "gateways"] as const;
type TabKey = (typeof TABS)[number];
const ROLE = { all: "Syncs and playbooks", syncs: "Syncs", playbooks: "Playbooks" };
export const ICONS = {
  frontend: GlobeIcon,
  api: ExchangeAltIcon,
  database: DatabaseIcon,
  valkey: StreamIcon,
  worker: CogsIcon,
  broker: PlugIcon,
  gateway: KIND_ICONS.gateway,
  zone: NetworkWiredIcon,
  machine: ServerIcon,
};
type Kind = keyof typeof ICONS;
const LOOK: Record<Health, { tone: string; icon: React.ReactNode }> = {
  ok: { tone: "success", icon: <CheckCircleIcon /> },
  warning: { tone: "progress", icon: <ExclamationTriangleIcon /> },
  down: { tone: "danger", icon: <ExclamationCircleIcon /> },
  off: { tone: "neutral", icon: <CircleIcon /> },
  idle: { tone: "neutral", icon: <CircleIcon /> },
};
const GATEWAY_WORDS: Record<GatewayHealth, string> = {
  ok: "reachable",
  warning: "unreachable from some",
  down: "unreachable",
  off: "not checked",
};
const GATEWAY_OPTIONS = (["ok", "warning", "down", "off"] as GatewayHealth[]).map((v) => ({
  value: v,
  label: GATEWAY_WORDS[v],
}));
const none = (text = "–") => <span className="glodrik-muted">{text}</span>;

/** A component's state as a badge (app.css .glodrik-badge), as everywhere a state shows; `why` as a tooltip. */
function HealthBadge({
  health,
  word,
  why,
}: {
  health: Health;
  word: string;
  why?: React.ReactNode;
}) {
  const look = LOOK[health];
  const badge = (
    <span
      className={`glodrik-badge glodrik-badge-compact glodrik-badge-${look.tone}`}
      tabIndex={why ? 0 : undefined}
    >
      {look.icon}
      {word}
    </span>
  );
  return why ? <Tooltip content={why}>{badge}</Tooltip> : badge;
}

function bytes(n: unknown): string {
  const v = Number(n);
  if (!Number.isFinite(v)) return "–";
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let i = 0,
    x = v;
  while (x >= 1024 && i < units.length - 1) {
    x /= 1024;
    i++;
  }
  return `${x.toFixed(i ? 1 : 0)} ${units[i]}`;
}

/** The services as rows: each frontend (or this page's, when none reports: a development server), each API instance,
 * PostgreSQL and Valkey. */
export interface Service {
  key: string;
  kind: Kind;
  name: string;
  sub: string;
  health: Health;
  word: string;
  version: string;
  details: string;
  why?: string | null;
}

export function services(t: Topology): Service[] {
  const version = import.meta.env.DEV
    ? "development build"
    : String(import.meta.env.VITE_GLODRIK_VERSION ?? "–");
  const out: Service[] = t.frontends?.length
    ? t.frontends.map((f) => {
        const d = f.details as {
          version?: string;
          cpu?: number;
          memory?: number;
          connections?: number;
          requests?: number;
        };
        const figures = [
          d.cpu !== undefined && `${(d.cpu * 100).toFixed(1)} % CPU`,
          d.memory !== undefined && bytes(d.memory),
          `${d.connections ?? 0} connections`,
          d.requests !== undefined && `${d.requests.toFixed(1)} requests/s`,
        ];
        return {
          key: `frontend:${f.name}`,
          kind: "frontend" as Kind,
          name: "Frontend",
          sub: f.name,
          health: f.status,
          word: "serving",
          version: d.version || "–",
          details: figures.filter(Boolean).join(" · "),
        };
      })
    : [
        {
          key: "frontend",
          kind: "frontend",
          name: "Frontend",
          sub: window.location.host,
          health: "ok",
          word: "serving",
          version,
          details: "This page, and /api forwarded to the backend",
        },
      ];
  if (!t.api.length)
    out.push({
      key: "api",
      kind: "api",
      name: "Backend",
      sub: "no heartbeat",
      health: "down",
      word: "down",
      version: "–",
      details: "–",
    });
  for (const a of t.api) {
    const d = a.details;
    const threads = Object.keys((d.threads ?? {}) as Record<string, boolean>).length;
    const stopped = (d.stopped_threads as string[] | undefined) ?? [];
    out.push({
      key: `api:${a.name}`,
      kind: "api",
      name: "Backend",
      sub: String(d.host ?? a.name),
      health: a.status,
      word: a.status === "ok" ? "running" : "threads stopped",
      version: String(d.version ?? "–"),
      details: `Since ${formatTime(String(d.started_at))} · ${threads} background threads`,
      why: stopped.length ? `Stopped: ${stopped.join(", ")}` : null,
    });
  }
  const db = t.database.details;
  out.push({
    key: "database",
    kind: "database",
    name: "PostgreSQL",
    sub: "Database",
    health: t.database.status,
    word:
      t.database.status === "down"
        ? "unreachable"
        : t.database.status === "warning"
          ? "busy"
          : "running",
    version: db.error ? "–" : String(db.version),
    why: db.error ? String(db.error) : null,
    details: db.error
      ? "–"
      : `${bytes(db.size_bytes)} · ${db.connections} of ${db.max_connections} connections`,
  });
  const v = t.valkey.details;
  const queues = Object.entries((v.worker_queues ?? {}) as Record<string, number>)
    .map(([k, n]) => `${k} ${n}`)
    .join(", ");
  out.push({
    key: "valkey",
    kind: "valkey",
    name: "Valkey",
    sub: "Queue and live events",
    health: t.valkey.status,
    word: t.valkey.status === "down" ? "unreachable" : "running",
    version: v.error ? "–" : String(v.version),
    why: v.error ? String(v.error) : null,
    details: v.error
      ? "–"
      : `${bytes(v.used_memory)} · ${v.connected_clients} clients · ${v.events} events waiting${queues ? ` · queues: ${queues}` : ""}`,
  });
  return out;
}

interface Box {
  id: string;
  kind: Kind;
  title: string;
  sub: string;
  health: Health;
  x: number;
  y: number;
  tab: TabKey;
  /** BOX_H unless set: a worker's brokers hang below it, smaller. */
  h?: number;
}
const BOX_W = 160,
  BOX_H = 52,
  GAP_Y = 14,
  COL = 186,
  MAX_COL = 6,
  SUB_H = 32,
  SUB_GAP = 8;

/** Every component in columns, left to right as a request goes: frontend, API instances, PostgreSQL and Valkey,
 * workers with their brokers below them, the gateways (inner ones right of the gateway they're reached through).
 * Solid lines: who talks to whom; a worker's line to a gateway has the colour of its latest check of it (the
 * brokers connect from the worker's host, the same way). Dashed: workers copying the sync worker's projects. A box
 * opens its tab. */
function Diagram({
  t,
  svc,
  onOpen,
}: {
  t: Topology;
  svc: Service[];
  onOpen: (tab: TabKey) => void;
}) {
  // Gateway groups aren't boxes: the workers connect to their members.
  const gwCols: Gateway[][] = [];
  for (const g of t.gateways.filter((x) => x.kind !== "group")) {
    const d = gatewayDepth(g, t.gateways);
    gwCols[d] ??= [];
    gwCols[d].push(g);
  }
  const players = t.workers.filter((w) => w.role !== "syncs");
  const fromService = (x: Service) => ({
    id: x.key,
    kind: x.kind,
    title: x.name,
    sub: x.sub,
    health: x.health,
    tab: "services" as TabKey,
  });
  const cols: Omit<Box, "x" | "y">[][] = [
    svc.filter((x) => x.kind === "frontend").map(fromService),
    svc.filter((x) => x.kind === "api").map(fromService),
    svc.filter((x) => x.kind === "database" || x.kind === "valkey").map(fromService),
    (t.workers.length ? t.workers : [null]).map((w) =>
      w
        ? {
            id: `worker:${w.name}`,
            kind: "worker" as Kind,
            title: w.name,
            sub: `${ROLE[w.role]} · ${workerWord(w)}`,
            health: workerHealth(w),
            tab: "workers" as TabKey,
          }
        : {
            id: "worker:none",
            kind: "worker" as Kind,
            title: "Workers",
            sub: "none registered",
            health: "down" as Health,
            tab: "workers" as TabKey,
          },
    ),
    ...gwCols.map((c) =>
      c.map((g) => ({
        id: `gateway:${g.id}`,
        kind: "gateway" as Kind,
        title: g.name,
        sub: `${g.address}:${g.port}`,
        health: g.status,
        tab: "gateways" as TabKey,
      })),
    ),
  ].filter((c) => c.length);
  // Long columns end in "n more", which opens the tab.
  const capped = cols.map((c) =>
    c.length <= MAX_COL
      ? c
      : [
          ...c.slice(0, MAX_COL - 1),
          {
            id: `more:${c[0]!.kind}`,
            kind: c[0]!.kind,
            title: `${c.length - MAX_COL + 1} more`,
            sub: "Open the list",
            health: "idle" as Health,
            tab: c[0]!.tab,
          },
        ],
  );
  // A worker taking playbooks has its brokers below it.
  const brokersOf = (id: string): Omit<Box, "x" | "y"> | null => {
    const w = players.find((p) => `worker:${p.name}` === id);
    if (!w) return null;
    const n = t.brokers.filter((b) => b.worker === w.name).length;
    return {
      id: `broker:${w.name}`,
      kind: "broker",
      title: n === 1 ? "1 broker" : `${n} brokers`,
      sub: `running on ${w.name}`,
      health: n ? "ok" : "idle",
      tab: "brokers",
      h: SUB_H,
    };
  };
  const slot = (b: Omit<Box, "x" | "y">) => BOX_H + (brokersOf(b.id) ? SUB_GAP + SUB_H : 0);
  const colHeight = (c: Omit<Box, "x" | "y">[]) =>
    c.reduce((sum, b) => sum + slot(b), 0) + (c.length - 1) * GAP_Y;
  const height = Math.max(...capped.map(colHeight)) + 32;
  const width = capped.length * COL - (COL - BOX_W) + 32;
  const boxes: Box[] = capped.flatMap((c, ci) => {
    let y = (height - colHeight(c)) / 2;
    return c.flatMap((b) => {
      const x = 16 + ci * COL,
        top = y,
        sub = brokersOf(b.id);
      y += slot(b) + GAP_Y;
      return sub
        ? [
            { ...b, x, y: top },
            { ...sub, x, y: top + BOX_H + SUB_GAP },
          ]
        : [{ ...b, x, y: top }];
    });
  });
  const byId = Object.fromEntries(boxes.map((b) => [b.id, b]));
  const of = (kind: Kind) => boxes.filter((b) => b.kind === kind);
  const lines: { from: Box; to: Box; dashed?: boolean; check?: Health; why?: string }[] = [];
  const link = (from?: Box, to?: Box, dashed = false, check?: Health, why?: string) => {
    if (from && to) lines.push({ from, to, dashed, check, why });
  };
  for (const a of of("api")) {
    for (const f of of("frontend")) link(f, a);
    for (const x of [...of("database"), ...of("valkey")]) if (x.health !== "off") link(a, x);
  }
  for (const w of of("worker")) link(of("valkey")[0], w);
  for (const w of players)
    for (const g of gwCols[0] ?? []) {
      const c = g.checks?.find((x) => x.worker === w.name);
      const why = `${w.name} to ${g.name}: ${!c ? "not checked" : c.ok ? "reachable" : c.error}`;
      link(
        byId[`worker:${w.name}`],
        byId[`gateway:${g.id}`],
        false,
        !c ? "off" : c.ok ? "ok" : "down",
        why,
      );
    }
  for (const g of t.gateways)
    for (const from of reachedFrom(g, t.gateways))
      link(byId[`gateway:${from}`], byId[`gateway:${g.id}`]);
  const sources = t.workers.filter((w) => w.source);
  for (const w of t.workers.filter((x) => x.role === "playbooks"))
    for (const src of sources) {
      link(byId[`worker:${w.name}`], byId[`worker:${src.name}`], true);
    }
  // A curve from one box's right edge to the next column's left edge.
  const curve = (a: Box, b: Box) => {
    const x1 = a.x + BOX_W,
      y1 = a.y + BOX_H / 2,
      x2 = b.x,
      y2 = b.y + BOX_H / 2,
      mid = (x1 + x2) / 2;
    return `M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`;
  };
  const cut = (x: string, n: number) => (x.length > n ? `${x.slice(0, n - 1)}…` : x);
  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      role="group"
      aria-label="Topology diagram"
      className="glodrik-topology"
      width={width}
      height={height}
    >
      {lines.map((l, i) =>
        l.dashed ? (
          // Workers in one column: out to the right and back.
          <path
            key={i}
            className="glodrik-topology-copy"
            d={`M ${l.from.x + BOX_W} ${l.from.y + BOX_H / 2} h 14 V ${l.to.y + BOX_H / 2} h -14`}
          />
        ) : (
          <path
            key={i}
            d={curve(l.from, l.to)}
            className={`glodrik-topology-line${l.check ? ` glodrik-topology-check-${l.check}` : ""}`}
          >
            {l.why && <title>{l.why}</title>}
          </path>
        ),
      )}
      {players.map((w) => {
        // A worker's brokers hang below it.
        const a = byId[`worker:${w.name}`],
          b = byId[`broker:${w.name}`];
        return (
          a &&
          b && (
            <path
              key={`brokers:${w.name}`}
              d={`M ${a.x + 24} ${a.y + BOX_H} V ${b.y}`}
              className="glodrik-topology-line"
            />
          )
        );
      })}
      {boxes.map((b) => {
        const Icon = ICONS[b.kind];
        const small = b.h !== undefined;
        return (
          <g
            key={b.id}
            className={`glodrik-topology-box glodrik-health-${b.health}`}
            role="button"
            tabIndex={0}
            aria-label={`${b.title}: ${b.sub}`}
            onClick={() => onOpen(b.tab)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onOpen(b.tab);
              }
            }}
          >
            <rect x={b.x} y={b.y} width={BOX_W} height={b.h ?? BOX_H} rx={8} />
            <circle
              cx={b.x + BOX_W - 13}
              cy={b.y + (small ? (b.h ?? 0) / 2 : 14)}
              r={4.5}
              className="glodrik-topology-dot"
            />
            <svg
              x={b.x + 11}
              y={b.y + (small ? ((b.h ?? 0) - 16) / 2 : 9)}
              width={16}
              height={16}
              className="glodrik-topology-icon"
              aria-hidden
            >
              <Icon />
            </svg>
            <text
              x={b.x + 33}
              y={b.y + (small ? (b.h ?? 0) / 2 + 5 : 22)}
              className="glodrik-topology-title"
            >
              {cut(b.title, 15)}
            </text>
            {!small && (
              <text x={b.x + 11} y={b.y + 41} className="glodrik-topology-sub">
                {cut(b.sub, 24)}
              </text>
            )}
          </g>
        );
      })}
    </svg>
  );
}

/** Hosts on different releases: the newest release's features wait for the last of them. */
function RollingUpdateNotice({
  hosts,
  onChange,
  onMachines,
}: {
  hosts: VersionHost[];
  onChange: () => void;
  /** Opens the Machines tab; missing where the installer registered none (Kubernetes). */
  onMachines?: () => void;
}) {
  const [forgetting, setForgetting] = useState<VersionHost | null>(null);
  const update = rollingUpdate(hosts);
  if (!update) return null;
  const on = update.releases.map((r) => `${r.release} on ${names(r.names)}`).join(", ");
  return (
    <>
      <Alert
        variant="info"
        isInline
        title={`Rolling update: Glodrik ${on}`}
        className="pf-v6-u-mt-md"
      >
        <p>
          The features of {update.newest} are available once {names(update.behind)}{" "}
          {update.behind.length > 1 ? "run" : "runs"} it.
          {onMachines && (
            <>
              {" "}
              <Button variant="link" isInline onClick={onMachines}>
                Show machines
              </Button>
            </>
          )}
        </p>
        {update.forgettable.map((h) => (
          <p key={h.name}>
            {h.name} is offline since {formatTime(h.seen_at)}.{" "}
            <Button variant="link" isInline onClick={() => setForgetting(h)}>
              Forget {h.name}
            </Button>
          </p>
        ))}
      </Alert>
      {forgetting && (
        <ConfirmModal
          title="Forget API host?"
          confirm="Forget API host"
          icon={<TrashIcon />}
          action={() => api.delete(`/api-hosts/${encodeURIComponent(forgetting.name)}`)}
          onClose={() => setForgetting(null)}
          onDone={() => {
            setForgetting(null);
            onChange();
          }}
        >
          <DialogObject
            label="API host"
            icon={<ExchangeAltIcon className="glodrik-tone-admin" aria-hidden />}
            name={forgetting.name}
          />
          <p>
            Its version no longer holds the newest features back. It's known again if it comes back.
          </p>
        </ConfirmModal>
      )}
    </>
  );
}

export function TopologyPage() {
  const topo = useLoad((s) => api.get<Topology>("/topology", s), []);
  const [params, setParams] = useSearchParams();
  const tab: TabKey = TABS.find((x) => x === params.get("tab")) ?? "services";
  const setTab = (k: TabKey) => setParams(k === "services" ? {} : { tab: k }, { replace: true });
  const [live, setLive] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // The machines the installer registered, for system admins; none on Kubernetes or from an API older than the UI.
  const machines = useLoad((s) => api.get<Machines>("/machines", s), []);
  const reload = useCallback(() => {
    topo.reload();
    machines.reload();
  }, [topo.reload, machines.reload]);
  useLiveRefresh(live, REFRESH_MS, reload);
  const installed = machines.data?.machines.length ? machines.data : null;
  const t = topo.data;
  const zones = useZones();
  const svc = useMemo(() => (t ? services(t) : []), [t]);
  const title = (label: string) => <TabTitleText>{label}</TabTitleText>;
  // Where the metrics store has PostgreSQL's and Valkey's figures: the instance that reported last.
  const stores = useLoad(async (s) => {
    const latest = async (component: string) => {
      const rows = await api.get<{ instance: string; last_seen: string }[]>(
        `/metrics/series?component=${component}`,
        s,
      );
      return [...rows].sort((a, b) => b.last_seen.localeCompare(a.last_seen))[0]?.instance;
    };
    return { postgresql: await latest("postgresql"), valkey: await latest("valkey") };
  }, []);

  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        <Flex
          justifyContent={{ default: "justifyContentSpaceBetween" }}
          alignItems={{ default: "alignItemsFlexStart" }}
        >
          <div>
            <Title headingLevel="h1">Topology</Title>
            <p className="glodrik-muted">Every part of this Glodrik and how it's doing.</p>
          </div>
          <LiveUpdates active={live} onToggle={() => setLive((on) => !on)} interval={REFRESH_MS} />
        </Flex>
        {(topo.error || error) && (
          <Alert variant="danger" isInline title={topo.error ?? error} className="pf-v6-u-mt-md" />
        )}
        {t && (
          <RollingUpdateNotice
            hosts={t.hosts ?? []}
            onChange={topo.reload}
            onMachines={installed ? () => setTab("machines") : undefined}
          />
        )}
        {t && (
          <div className="glodrik-panel glodrik-topology-panel">
            <Diagram t={t} svc={svc} onOpen={setTab} />
          </div>
        )}
        {t && (
          <Tabs
            activeKey={tab}
            onSelect={(_e, k) => setTab(k as TabKey)}
            aria-label="Topology"
            className="pf-v6-u-mt-md"
          >
            <Tab eventKey="services" title={title("Services")} />
            {installed && <Tab eventKey="machines" title={title("Machines")} />}
            <Tab eventKey="workers" title={title("Workers")} />
            <Tab eventKey="zones" title={title("Zones")} />
            <Tab eventKey="brokers" title={title("Brokers")} />
            <Tab eventKey="gateways" title={title("Gateways")} />
          </Tabs>
        )}
      </PageSection>
      <PageSection isFilled>
        {t && tab === "services" && (
          <PerformanceCharts live={live} choices={serviceChoices(t, stores.data)} />
        )}
        {t && tab === "services" && <ServicesTab rows={svc} />}
        {t && tab === "machines" && installed && (
          <MachinesTab
            data={installed}
            zones={zones.data ?? []}
            state={(m) => <MachineState m={m} gateways={t.gateways} />}
            identity={(m, note) => (
              <Identity
                kind="machine"
                name={m.name}
                sub={
                  <>
                    {m.address && (
                      <div>{`${m.address}${m.port && m.port !== 22 ? `:${m.port}` : ""}`}</div>
                    )}
                    {note && <div>{note}</div>}
                  </>
                }
              />
            )}
            onChange={reload}
            onError={setError}
          />
        )}
        {t && tab === "workers" && (
          <PerformanceCharts
            live={live}
            choices={t.workers.map((w) => ({
              key: `worker:${w.name}`,
              label: `Worker ${w.name}`,
              kind: "worker" as const,
              instance: w.name,
            }))}
          />
        )}
        {t && tab === "workers" && (
          <WorkersTab
            workers={t.workers}
            zones={zones.data ?? []}
            onChange={topo.reload}
            onError={setError}
          />
        )}
        {t && tab === "zones" && zones.data && (
          <ZonesTab
            zones={zones.data}
            onChange={() => {
              zones.reload();
              topo.reload();
            }}
          />
        )}
        {t && tab === "brokers" && (
          <PerformanceCharts
            live={live}
            choices={t.workers.map((w) => ({
              key: `brokers:${w.name}`,
              label: `Brokers on ${w.name}`,
              kind: "brokers" as const,
              instance: w.name,
            }))}
          />
        )}
        {t && tab === "brokers" && <BrokersTab brokers={t.brokers} />}
        {t && tab === "gateways" && (
          <PerformanceCharts
            live={live}
            choices={t.gateways.map((g) => ({
              key: `gateway:${g.id}`,
              label: g.name,
              kind: "gateway" as const,
              labels: { gateway: g.id },
            }))}
          />
        )}
        {t && tab === "gateways" && <GatewaysTab gateways={t.gateways} onChange={topo.reload} />}
      </PageSection>
    </>
  );
}

/** The Services tab's components with graphs: each frontend, what browsers saw, each API instance, PostgreSQL and
 * Valkey (once they reported). */
function serviceChoices(
  t: Topology,
  stores: { postgresql?: string; valkey?: string } | undefined,
): PerfChoice[] {
  const out: PerfChoice[] = (t.frontends ?? []).map((f) => ({
    key: `frontend:${f.name}`,
    label: `Frontend ${f.name}`,
    kind: "frontend" as const,
    instance: f.name,
  }));
  out.push({ key: "browsers", label: "Clients", kind: "browsers" });
  out.push(
    ...t.api.map((c) => ({
      key: `api:${c.name}`,
      label: `Backend ${c.name}`,
      kind: "api" as const,
      instance: c.name,
    })),
  );
  if (stores?.postgresql)
    out.push({
      key: "postgresql",
      label: "PostgreSQL",
      kind: "postgresql",
      instance: stores.postgresql,
    });
  if (stores?.valkey)
    out.push({ key: "valkey", label: "Valkey", kind: "valkey", instance: stores.valkey });
  return out;
}

function Identity({
  kind,
  name,
  sub,
}: {
  kind: Kind;
  name: React.ReactNode;
  sub?: React.ReactNode;
}) {
  const Icon = ICONS[kind];
  return (
    <div className="glodrik-row-identity">
      <span className="glodrik-row-icon">
        <Icon className="glodrik-tone-admin" aria-hidden />
      </span>
      <div>
        <div className="glodrik-strong">{name}</div>
        {sub && <div className="glodrik-muted">{sub}</div>}
      </div>
    </div>
  );
}

/** By its API and worker, or for a machine without them by its gateway's checks. */
function MachineState({ m, gateways }: { m: Machine; gateways: Gateway[] }) {
  if (m.online !== null)
    return <HealthBadge health={m.online ? "ok" : "down"} word={m.online ? "online" : "offline"} />;
  const status = gateways.find((g) => g.id === m.gateway_id)?.status ?? "off";
  return <HealthBadge health={status} word={GATEWAY_WORDS[status]} />;
}

const HEALTH_ORDER: Record<Health, number> = { ok: 0, warning: 1, down: 2, idle: 3, off: 4 };

function ServicesTab({ rows }: { rows: Service[] }) {
  const { sorted, th } = useSort(rows, {
    service: (x) => x.name,
    state: (x) => HEALTH_ORDER[x.health],
    version: (x) => x.version,
    details: (x) => x.details,
  });
  return (
    <div className="glodrik-panel">
      <Table aria-label="Services" variant="compact">
        <Thead>
          <Tr>
            <Th sort={th("service")}>Service</Th>
            <Th sort={th("state")}>State</Th>
            <Th sort={th("version")}>Version</Th>
            <Th sort={th("details")}>Details</Th>
          </Tr>
        </Thead>
        <Tbody>
          {sorted.map((s) => (
            <Tr key={s.key}>
              <Td dataLabel="Service">
                <Identity kind={s.kind} name={s.name} sub={s.sub} />
              </Td>
              <Td dataLabel="State">
                <HealthBadge health={s.health} word={s.word} why={s.why} />
              </Td>
              <Td dataLabel="Version" className="glodrik-mono">
                {s.version}
              </Td>
              <Td dataLabel="Details">{s.details}</Td>
            </Tr>
          ))}
        </Tbody>
      </Table>
    </div>
  );
}

/** A worker's settings in a few words: its jobs at a time, then a copying worker's self-healing or, for a worker
 * taking syncs, its Library jobs; [first line, second line]. */
function settingsText(w: Worker): [string, string] | null {
  if (!w.capacity) return null;
  const n = w.capacity.jobs;
  const first = `${n} ${n === 1 ? "job" : "jobs"} at a time`;
  if (w.role === "playbooks")
    return [first, `Self-healing ${w.self_heal ? `every ${w.self_heal_minutes} min` : "off"}`];
  if (!w.library) return [first, ""];
  const { jobs } = w.library;
  return [first, `${jobs} Library ${jobs === 1 ? "job" : "jobs"}`];
}

function WorkersTab({
  workers,
  zones,
  onChange,
  onError,
}: {
  workers: Worker[];
  zones: Zone[];
  onChange: () => void;
  onError: (e: string | null) => void;
}) {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [editing, setEditing] = useState<Worker | null>(null);
  const [removing, setRemoving] = useState<Worker | null>(null);
  const { sorted, th } = useSort(
    workers,
    {
      name: (w) => w.name,
      takes: (w) => ROLE[w.role],
      zone: (w) => zoneName(zones, w.zone_id),
      state: (w) => HEALTH_ORDER[workerHealth(w)],
      heartbeat: (w) => -new Date(w.last_seen_at).getTime(),
      running: (w) => w.running,
      version: (w) => w.version,
      settings: (w) => settingsText(w)?.join(" ") ?? null,
    },
    { key: "name", dir: "asc" },
  );
  async function act(f: () => Promise<unknown>) {
    onError(null);
    try {
      await f();
      onChange();
    } catch (e) {
      onError(e instanceof Error ? e.message : String(e));
    }
  }
  if (!workers.length)
    return (
      <div className="glodrik-panel">
        <EmptyState titleText="No worker has registered yet" headingLevel="h2" variant="sm" />
      </div>
    );
  return (
    <>
      <div className="glodrik-panel">
        <Table aria-label="Workers" variant="compact">
          <Thead>
            <Tr>
              <Th screenReaderText="Copies" />
              <Th sort={th("name")} modifier="nowrap">
                Worker
              </Th>
              <Th sort={th("takes")}>Takes</Th>
              <Th sort={th("zone")}>Zone</Th>
              <Th sort={th("state")} modifier="nowrap">
                State
              </Th>
              <Th sort={th("heartbeat")} modifier="nowrap">
                Last heartbeat
              </Th>
              <Th sort={th("running")} className="glodrik-number" modifier="nowrap">
                Running
              </Th>
              <Th sort={th("version")} modifier="nowrap">
                Version
              </Th>
              <Th sort={th("settings")} modifier="nowrap">
                Settings
              </Th>
              <Th screenReaderText="Actions" />
            </Tr>
          </Thead>
          {sorted.map((w, i) => {
            const expanded = open.has(w.id);
            const failed = w.copies.filter((c) => c.status === "failed").length;
            const copying = w.role === "playbooks";
            const settings = settingsText(w);
            return (
              <Tbody key={w.id} isExpanded={expanded}>
                <Tr>
                  <Td
                    expand={
                      w.copies.length
                        ? {
                            rowIndex: i,
                            isExpanded: expanded,
                            onToggle: () =>
                              setOpen((o) => {
                                const n = new Set(o);
                                if (n.has(w.id)) n.delete(w.id);
                                else n.add(w.id);
                                return n;
                              }),
                          }
                        : undefined
                    }
                  />
                  <Td dataLabel="Worker">
                    <Identity
                      kind="worker"
                      name={w.name}
                      sub={w.source && <span className="glodrik-mono">Source {w.source}</span>}
                    />
                  </Td>
                  <Td dataLabel="Takes">{ROLE[w.role]}</Td>
                  <Td dataLabel="Zone">{zoneName(zones, w.zone_id)}</Td>
                  <Td dataLabel="State">
                    <HealthBadge health={workerHealth(w)} word={workerWord(w)} why={workerWhy(w)} />
                    {copying && (
                      <div className="glodrik-muted">
                        {w.copies.length} copies{failed ? `, ${failed} failed` : ""}
                      </div>
                    )}
                  </Td>
                  <Td dataLabel="Last heartbeat" modifier="nowrap">
                    <Tooltip content={formatTime(w.last_seen_at)}>
                      <span tabIndex={0}>{formatAgo(w.last_seen_at)}</span>
                    </Tooltip>
                  </Td>
                  <Td dataLabel="Running" className="glodrik-number">
                    {w.running}
                  </Td>
                  <Td dataLabel="Version" className="glodrik-mono">
                    {w.version ?? "–"}
                  </Td>
                  <Td dataLabel="Settings" modifier="nowrap">
                    {settings ? (
                      <>
                        {settings[0]}
                        <div className="glodrik-muted">{settings[1]}</div>
                      </>
                    ) : (
                      none()
                    )}
                  </Td>
                  <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                    <RowActions
                      name={w.name}
                      main={
                        copying && {
                          label: w.resync_requested_at ? "Resync requested" : "Resync",
                          icon: <SyncIcon />,
                          disabled: !!w.resync_requested_at,
                          onClick: () => void act(() => api.post(`/workers/${w.id}/resync`, {})),
                        }
                      }
                      edit={() => setEditing(w)}
                      more={[
                        w.state === "disabled"
                          ? {
                              label: "Enable",
                              onClick: () =>
                                void act(() => api.patch(`/workers/${w.id}`, { enabled: true })),
                            }
                          : {
                              label: "Disable",
                              warning: true,
                              onClick: () =>
                                void act(() => api.patch(`/workers/${w.id}`, { enabled: false })),
                            },
                        {
                          label: "Remove",
                          danger: true,
                          onClick: () => setRemoving(w),
                          disabled: w.online && "It's online",
                        },
                      ]}
                    />
                  </Td>
                </Tr>
                {w.copies.length > 0 && (
                  <Tr isExpanded={expanded}>
                    <Td colSpan={10}>
                      <ExpandableRowContent>
                        <CopiesTable w={w} />
                      </ExpandableRowContent>
                    </Td>
                  </Tr>
                )}
              </Tbody>
            );
          })}
        </Table>
      </div>
      {editing && (
        <WorkerSettingsModal
          worker={editing}
          onClose={() => setEditing(null)}
          onDone={() => {
            setEditing(null);
            onChange();
          }}
        />
      )}
      {removing && (
        <ConfirmModal
          title="Remove worker?"
          confirm="Remove worker"
          icon={<TrashIcon />}
          action={() => api.delete(`/workers/${removing.id}`)}
          onClose={() => setRemoving(null)}
          onDone={() => {
            setRemoving(null);
            onChange();
          }}
        >
          <DialogObject
            label="Worker"
            icon={<CogsIcon className="glodrik-tone-admin" aria-hidden />}
            name={removing.name}
          />
          <p>It's offline. Glodrik forgets it; it registers again if it comes back.</p>
        </ConfirmModal>
      )}
    </>
  );
}

/** Topology › Zones: worker zones, their workers and where they're used. */
function ZonesTab({ zones, onChange }: { zones: Zone[]; onChange: () => void }) {
  const [editing, setEditing] = useState<Zone | "new" | null>(null);
  const [deleting, setDeleting] = useState<Zone | null>(null);
  const { sorted, th } = useSort(
    zones,
    {
      name: (z) => z.name,
      workers: (z) => z.workers.length,
      used: (z) => z.used,
    },
    { key: "name", dir: "asc" },
  );
  return (
    <>
      <div className="glodrik-panel">
        <Toolbar>
          <ToolbarContent>
            <ToolbarItem align={{ default: "alignEnd" }}>
              <Button variant="secondary" icon={<PlusIcon />} onClick={() => setEditing("new")}>
                New zone
              </Button>
            </ToolbarItem>
          </ToolbarContent>
        </Toolbar>
        {zones.length ? (
          <Table aria-label="Zones" variant="compact">
            <Thead>
              <Tr>
                <Th sort={th("name")}>Zone</Th>
                <Th sort={th("workers")}>Workers</Th>
                <Th sort={th("used")} className="glodrik-number" modifier="nowrap">
                  Set on
                </Th>
                <Th screenReaderText="Actions" />
              </Tr>
            </Thead>
            <Tbody>
              {sorted.map((z) => (
                <Tr key={z.id}>
                  <Td dataLabel="Zone">
                    <Identity kind="zone" name={z.name} sub={z.description || undefined} />
                  </Td>
                  <Td dataLabel="Workers">{z.workers.length ? z.workers.join(", ") : none()}</Td>
                  <Td dataLabel="Set on" className="glodrik-number">
                    {z.used}
                  </Td>
                  <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                    <RowActions
                      name={z.name}
                      edit={() => setEditing(z)}
                      remove={
                        z.workers.length || z.used
                          ? { disabled: "Workers are in it, or it's set on inventories or sources" }
                          : () => setDeleting(z)
                      }
                    />
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        ) : (
          <EmptyState titleText="No worker zones" headingLevel="h2" variant="sm">
            Every worker is in the main zone.
          </EmptyState>
        )}
      </div>
      {editing && (
        <ZoneModal
          zone={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onDone={() => {
            setEditing(null);
            onChange();
          }}
        />
      )}
      {deleting && (
        <ConfirmModal
          title="Delete zone?"
          confirm="Delete zone"
          icon={<TrashIcon />}
          action={() => api.delete(`/zones/${deleting.id}`)}
          onClose={() => setDeleting(null)}
          onDone={() => {
            setDeleting(null);
            onChange();
          }}
        >
          <DialogObject
            label="Zone"
            icon={<NetworkWiredIcon className="glodrik-tone-admin" aria-hidden />}
            name={deleting.name}
          />
        </ConfirmModal>
      )}
    </>
  );
}

function ZoneModal({
  zone,
  onClose,
  onDone,
}: {
  zone: Zone | null;
  onClose: () => void;
  onDone: () => void;
}) {
  const [name, setName] = useState(zone?.name ?? "");
  const [description, setDescription] = useState(zone?.description ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const valid = /^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$/.test(name.trim());
  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    setBusy(true);
    setError(null);
    const body = { name: name.trim(), description: description.trim() };
    try {
      if (zone) await api.patch(`/zones/${zone.id}`, body);
      else await api.post("/zones", body);
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }
  return (
    <Modal variant="small" isOpen onClose={busy ? undefined : onClose} aria-labelledby="zone-title">
      <ModalHeader title={zone ? `Edit ${zone.name}` : "New zone"} labelId="zone-title" />
      <ModalBody className="glodrik-dialog-body">
        <Form id="zone-form" onSubmit={save}>
          {error && <Alert variant="danger" isInline title={error} />}
          <FormGroup label="Name" isRequired fieldId="zone-name">
            <TextInput
              id="zone-name"
              value={name}
              onChange={(_e, v) => setName(v)}
              isRequired
              maxLength={63}
              autoFocus
              className="glodrik-mono"
              validated={!name || valid ? "default" : "error"}
            />
            <Helper>
              Its workers set <span className="glodrik-mono">GLODRIK_WORKER_ZONE</span> to it
            </Helper>
          </FormGroup>
          <FormGroup label="Description" fieldId="zone-description">
            <TextInput
              id="zone-description"
              value={description}
              onChange={(_e, v) => setDescription(v)}
              maxLength={1000}
            />
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          form="zone-form"
          icon={<CheckIcon />}
          isLoading={busy}
          isDisabled={busy || !valid}
        >
          {zone ? "Save" : "Add zone"}
        </Button>
      </ModalFooter>
    </Modal>
  );
}

/** A copying worker's copies of the projects, in its expanded row. */
function CopiesTable({ w }: { w: Worker }) {
  const { sorted, th } = useSort(
    w.copies,
    {
      project: (c) => c.project_name,
      copy: (c) => c.status,
      asof: (c) => (c.as_of ? -new Date(c.as_of).getTime() : null),
      source: (c) => c.source,
      error: (c) => c.error,
    },
    { key: "project", dir: "asc" },
  );
  return (
    <Table aria-label={`Copies of ${w.name}`} variant="compact" borders={false}>
      <Thead>
        <Tr>
          <Th sort={th("project")}>Project</Th>
          <Th sort={th("copy")}>Copy</Th>
          <Th sort={th("asof")}>As of</Th>
          <Th sort={th("source")}>Source</Th>
          <Th sort={th("error")}>Error</Th>
        </Tr>
      </Thead>
      <Tbody>
        {sorted.map((c) => (
          <Tr key={c.project_id}>
            <Td dataLabel="Project">
              <Link to={`/projects/${c.project_id}`}>
                {c.project_name || shortCommit(c.project_id)}
              </Link>
            </Td>
            <Td dataLabel="Copy">
              <HealthBadge
                health={
                  { ok: "ok", failed: "down", missing: "warning", copying: "idle" }[
                    c.status
                  ] as Health
                }
                word={c.status === "missing" ? "not on the source" : c.status}
              />
            </Td>
            <Td dataLabel="As of">{c.as_of ? formatTime(c.as_of) : none()}</Td>
            <Td dataLabel="Source" className="glodrik-mono">
              {c.source ?? "–"}
            </Td>
            <Td dataLabel="Error">{c.error ?? ""}</Td>
          </Tr>
        ))}
      </Tbody>
    </Table>
  );
}

/** A worker's settings: its jobs at a time, a copying worker's self-healing (a down worker resyncs on its own every
 * so many minutes), a worker taking syncs its Library jobs. What its environment sets is locked. */
function WorkerSettingsModal({
  worker,
  onClose,
  onDone,
}: {
  worker: Worker;
  onClose: () => void;
  onDone: () => void;
}) {
  const copying = worker.role === "playbooks";
  const reported = worker.library;
  const capacity = worker.capacity;
  const [parallel, setParallel] = useState(
    worker.parallel_jobs ? String(worker.parallel_jobs) : "",
  );
  const [on, setOn] = useState(worker.self_heal);
  const [minutes, setMinutes] = useState(String(worker.self_heal_minutes));
  const [jobs, setJobs] = useState(worker.library_jobs ? String(worker.library_jobs) : "");
  const [threads, setThreads] = useState(
    worker.library_threads ? String(worker.library_threads) : "",
  );
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const chosen = {
    library_jobs: jobs ? Number(jobs) : null,
    library_threads: threads ? Number(threads) : null,
  };
  const auto =
    reported &&
    libraryCapacity(
      reported.cpus,
      reported.memory_mb ?? capacity?.memory_mb ?? 0,
      reported.locked.includes("jobs") ? reported.jobs : chosen.library_jobs,
      null,
    );
  const suggested = (n: number | undefined) =>
    `Suggested based on CPU and memory${n === undefined ? "" : `: ${n}`}`;
  const parallelJobs = parallel ? Number(parallel) : null;
  const changed =
    parallelJobs !== worker.parallel_jobs ||
    (copying
      ? on !== worker.self_heal || Number(minutes) !== worker.self_heal_minutes
      : chosen.library_jobs !== worker.library_jobs ||
        chosen.library_threads !== worker.library_threads);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.patch(`/workers/${worker.id}`, {
        parallel_jobs: parallelJobs,
        ...(copying ? { self_heal: on, self_heal_minutes: Number(minutes) } : chosen),
      });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }
  // Up to the worker's CPUs (at least 4), or what was chosen before.
  const most = Math.min(
    LIBRARY_MAX,
    Math.max(4, reported?.cpus ?? 16, worker.library_jobs ?? 0, worker.library_threads ?? 0),
  );
  // Jobs mostly wait for their hosts: up to 4 per CPU.
  const mostParallel = Math.min(
    PARALLEL_MAX,
    Math.max(8, 4 * (capacity?.cpus ?? 4), worker.parallel_jobs ?? 0),
  );
  const numbers = (suggestion: string, length = most) => [
    { value: "", label: suggestion },
    ...Array.from({ length }, (_, i) => ({
      value: String(i + 1),
      label: String(i + 1),
    })),
  ];
  const locked = (what: "jobs" | "threads", env: string) =>
    reported?.locked.includes(what) && (
      <Helper>
        Set by <span className="glodrik-mono">{env}</span> on the worker
      </Helper>
    );
  return (
    <Modal
      variant="small"
      isOpen
      onClose={busy ? undefined : onClose}
      aria-labelledby="worker-title"
    >
      <ModalHeader title={`Settings of ${worker.name}`} labelId="worker-title" />
      <ModalBody className="glodrik-dialog-body">
        <Form id="worker-form" onSubmit={save}>
          {error && <Alert variant="danger" isInline title={error} />}
          <FormGroup label="Jobs at a time" fieldId="parallel-jobs">
            <MenuSelect
              id="parallel-jobs"
              value={capacity?.locked ? String(capacity.jobs) : parallel}
              onChange={setParallel}
              isDisabled={!!capacity?.locked}
              options={numbers(
                suggested(capacity ? jobCapacity(capacity.cpus, capacity.memory_mb) : undefined),
                Math.max(mostParallel, capacity?.locked ? capacity.jobs : 0),
              )}
            />
            {capacity?.locked && (
              <Helper>
                Set by <span className="glodrik-mono">GLODRIK_WORKER_PARALLEL_JOBS</span> on the
                worker
              </Helper>
            )}
          </FormGroup>
          {copying ? (
            <>
              <Checkbox
                id="heal-on"
                label="Resync on its own while it's down"
                isChecked={on}
                onChange={(_e, v) => setOn(v)}
              />
              <FormGroup label="Every" fieldId="heal-minutes">
                <MenuSelect
                  id="heal-minutes"
                  value={minutes}
                  onChange={setMinutes}
                  isDisabled={!on}
                  options={[1, 2, 5, 10, 15, 30, 60].map((m) => ({
                    value: String(m),
                    label: `${m} min`,
                  }))}
                />
              </FormGroup>
            </>
          ) : (
            <>
              <FormGroup label="Library jobs at a time" fieldId="library-jobs">
                <MenuSelect
                  id="library-jobs"
                  value={reported?.locked.includes("jobs") ? String(reported.jobs) : jobs}
                  onChange={setJobs}
                  isDisabled={!!reported?.locked.includes("jobs")}
                  options={numbers(suggested(auto?.jobs))}
                />
                {locked("jobs", "GLODRIK_WORKER_LIBRARY_JOBS")}
              </FormGroup>
              <FormGroup
                label="Versions each Library job imports at once"
                fieldId="library-threads"
              >
                <MenuSelect
                  id="library-threads"
                  value={reported?.locked.includes("threads") ? String(reported.threads) : threads}
                  onChange={setThreads}
                  isDisabled={!!reported?.locked.includes("threads")}
                  options={numbers(suggested(auto?.threads))}
                />
                {locked("threads", "GLODRIK_WORKER_LIBRARY_THREADS")}
              </FormGroup>
            </>
          )}
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          form="worker-form"
          icon={<CheckIcon />}
          isLoading={busy}
          isDisabled={busy || !changed}
        >
          Save
        </Button>
      </ModalFooter>
    </Modal>
  );
}

function BrokersTab({ brokers }: { brokers: Broker[] }) {
  const { sorted, th } = useSort(brokers, {
    broker: (b) => b.number,
    job: (b) => b.template_name,
    worker: (b) => b.worker,
    since: (b) => (b.started_at ? -new Date(b.started_at).getTime() : null),
  });
  const paging = usePaging(sorted);
  return (
    <>
      <div className="glodrik-panel">
        <Table aria-label="Brokers" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("broker")}>Broker</Th>
              <Th sort={th("job")}>Job</Th>
              <Th sort={th("worker")}>Worker</Th>
              <Th sort={th("since")} modifier="nowrap">
                Running since
              </Th>
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((b) => (
              <Tr key={b.job_id}>
                <Td dataLabel="Broker">
                  <Identity
                    kind="broker"
                    name={`Broker of #${b.number}`}
                    sub="Holds the job's SSH logins"
                  />
                </Td>
                <Td dataLabel="Job">
                  <Link to={`/jobs/${b.job_id}`} className="glodrik-name-link">
                    #{b.number} {b.template_name}
                  </Link>
                </Td>
                <Td dataLabel="Worker">{b.worker ?? none()}</Td>
                <Td dataLabel="Running since" modifier="nowrap">
                  {b.started_at ? (
                    <Tooltip content={formatTime(b.started_at)}>
                      <span tabIndex={0}>{formatAgo(b.started_at)}</span>
                    </Tooltip>
                  ) : (
                    none()
                  )}
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
        {!brokers.length && (
          <EmptyState titleText="No playbook is running" headingLevel="h2" variant="sm" />
        )}
      </div>
      {brokers.length > 0 && (
        <TableFooter
          {...paging.footer}
          notes="One per running playbook job, beside its execution environment"
        />
      )}
    </>
  );
}

/** The state badge's tooltip: each worker's latest check, the gateway it's reached through, or a group's members. */
function gatewayWhy(g: Gateway, all: Gateway[]): React.ReactNode {
  if (g.kind === "group") {
    const { members, up, checked } = groupMembers(g, all);
    return (
      <>
        {checked ? `${up} of ${members.length} members reachable` : "No member checked lately"}
        <ul className="glodrik-plain-list">
          {members.map((m) => (
            <li key={m.id}>
              {m.name}: {GATEWAY_WORDS[(m.status ?? "off") as GatewayHealth]}
            </li>
          ))}
        </ul>
      </>
    );
  }
  const via = g.via_id ? all.find((x) => x.id === g.via_id)?.name : undefined;
  if (g.via_id) return `Has the state of ${via ?? "the gateway it's reached through"}`;
  if (!g.checks?.length) return "No worker taking playbooks checked it in the last 45 seconds";
  return (
    <ul className="glodrik-plain-list">
      {g.checks.map((c) => (
        <li key={c.worker}>
          {c.worker}: {c.ok ? `reachable (${Math.round((c.seconds ?? 0) * 1000)} ms)` : c.error}
        </li>
      ))}
    </ul>
  );
}

function GatewaysTab({ gateways, onChange }: { gateways: Gateway[]; onChange: () => void }) {
  const navigate = useNavigate();
  const [deleting, setDeleting] = useState<Gateway | null>(null);
  const [copying, setCopying] = useState<Gateway | null>(null);
  const [search, setSearch] = useState("");
  const [states, setStates] = useState<string[]>([]);
  const q = search.trim().toLowerCase();
  const shown = gateways.filter(
    (g) =>
      (!q || [g.name, g.address ?? "", g.owner].some((v) => v.toLowerCase().includes(q))) &&
      (!states.length || states.includes(g.status)),
  );
  const { sorted, th } = useSort(
    shown,
    {
      name: (g) => g.name,
      address: (g) => gatewayTarget(gatewayFields(g)),
      hosts: (g) => g.hosts,
      day: (g) => g.reached + g.unreachable,
      last: (g) => (g.last_used_at ? -new Date(g.last_used_at).getTime() : null),
      state: (g) => HEALTH_ORDER[g.status],
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, JSON.stringify([q, states]));
  const filtered = !!(q || states.length);
  const clearFilters = () => {
    setSearch("");
    setStates([]);
  };
  const name = (id: string | null) => gateways.find((g) => g.id === id)?.name;
  return (
    <>
      <div className="glodrik-panel">
        <Toolbar clearAllFilters={clearFilters}>
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput
                aria-label="Find a gateway"
                placeholder="Find a gateway…"
                value={search}
                onChange={(_e, v) => setSearch(v)}
                onClear={() => setSearch("")}
                style={{ minWidth: "18rem" }}
              />
            </ToolbarItem>
            <ToolbarGroup variant="filter-group">
              <FilterSelect
                category="State"
                options={GATEWAY_OPTIONS}
                chosen={states}
                onChange={setStates}
              />
            </ToolbarGroup>
            <ToolbarItem align={{ default: "alignEnd" }}>
              <Button
                variant="secondary"
                icon={<PlusIcon />}
                onClick={() => navigate("/topology/gateways/new")}
              >
                New gateway
              </Button>
            </ToolbarItem>
          </ToolbarContent>
        </Toolbar>
        <Table aria-label="Gateways" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("name")}>Gateway</Th>
              <Th sort={th("address")}>Address</Th>
              <Th sort={th("hosts")} className="glodrik-number" modifier="nowrap">
                Hosts
              </Th>
              <Th sort={th("day")} modifier="nowrap">
                Last 24 hours
              </Th>
              <Th sort={th("last")} modifier="nowrap">
                Last used
              </Th>
              <Th sort={th("state")}>State</Th>
              <Th screenReaderText="Actions" />
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((g) => (
              <Tr key={g.id}>
                <Td dataLabel="Gateway">
                  <Identity kind="gateway" name={g.name} sub={g.owner} />
                </Td>
                <Td dataLabel="Address">
                  {g.kind === "group" ? (
                    <>
                      <div>{gatewayTarget(gatewayFields(g))}</div>
                      <div className="glodrik-muted glodrik-small">
                        {groupMembers(g, gateways)
                          .members.map((m) => m.name)
                          .join(", ")}
                      </div>
                    </>
                  ) : (
                    <div className="glodrik-mono glodrik-break">
                      {g.address}:{g.port}
                    </div>
                  )}
                  {g.via_id && (
                    <div className="glodrik-muted glodrik-small">
                      through {name(g.via_id) ?? "one you can't see"}
                    </div>
                  )}
                </Td>
                <Td dataLabel="Hosts" className="glodrik-number">
                  {g.hosts}
                </Td>
                <Td dataLabel="Last 24 hours">
                  {!(g.reached + g.unreachable) ? (
                    none("No connections")
                  ) : (
                    <>
                      {g.reached} connections
                      {g.unreachable > 0 && (
                        <span className="glodrik-danger-text"> · {g.unreachable} failed</span>
                      )}
                    </>
                  )}
                </Td>
                <Td dataLabel="Last used" modifier="nowrap">
                  {g.last_used_at ? (
                    <Tooltip content={formatTime(g.last_used_at)}>
                      <span tabIndex={0}>{formatAgo(g.last_used_at)}</span>
                    </Tooltip>
                  ) : (
                    none()
                  )}
                </Td>
                <Td dataLabel="State">
                  <HealthBadge
                    health={g.status}
                    word={GATEWAY_WORDS[g.status]}
                    why={gatewayWhy(g, gateways)}
                  />
                </Td>
                <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                  <RowActions
                    name={g.name}
                    edit={`/topology/gateways/${g.id}/edit`}
                    more={[{ label: "Copy", onClick: () => setCopying(g) }]}
                    remove={() => setDeleting(g)}
                  />
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
        {!shown.length && (
          <EmptyState
            titleText={gateways.length ? "No gateway matches" : "No gateways"}
            headingLevel="h2"
            variant="sm"
          >
            {filtered && (
              <Button variant="link" onClick={clearFilters}>
                Clear the filters
              </Button>
            )}
          </EmptyState>
        )}
      </div>
      {shown.length > 0 && (
        <TableFooter
          {...paging.footer}
          notes="State: the workers' checks every 15 seconds; Last 24 hours: the brokers' connections through them"
        />
      )}
      {copying && <CopyModal kind="gateway" item={copying} onClose={() => setCopying(null)} />}
      {deleting && (
        <DeleteGatewayModal
          gateway={deleting}
          behind={gateways.filter((g) => g.via_id === deleting.id)}
          groups={groupsOf(deleting, gateways)}
          onClose={() => setDeleting(null)}
          onDone={onChange}
        />
      )}
    </>
  );
}

/** Delete a gateway, on the dialog blueprint: not while hosts or other gateways connect through it, or while it's in
 * a gateway group. */
function DeleteGatewayModal({
  gateway,
  behind,
  groups,
  onClose,
  onDone,
}: {
  gateway: Gateway;
  behind: Gateway[];
  groups: Gateway[];
  onClose: () => void;
  onDone: () => void;
}) {
  const left = [
    gateway.hosts > 0 && `${gateway.hosts} host${gateway.hosts === 1 ? "" : "s"}`,
    behind.length > 0 &&
      `${behind.length === 1 ? "gateway" : "gateways"} ${behind.map((g) => g.name).join(", ")}`,
  ].filter(Boolean);
  return (
    <ConfirmModal
      title={gateway.kind === "group" ? "Delete gateway group?" : "Delete gateway?"}
      confirm={gateway.kind === "group" ? "Delete gateway group" : "Delete gateway"}
      icon={<TrashIcon />}
      disabled={left.length > 0 || groups.length > 0}
      action={() => api.delete(`/gateways/${gateway.id}`)}
      onClose={onClose}
      onDone={() => {
        onClose();
        onDone();
      }}
    >
      <DialogObject
        kind="gateway"
        label={gateway.kind === "group" ? "Gateway group" : "Gateway"}
        name={gateway.name}
        detail={gatewayTarget(gatewayFields(gateway))}
      />
      {left.length > 0 && (
        <p>
          It can't be deleted while {left.join(" and ")}{" "}
          {gateway.hosts + behind.length === 1 ? "connects" : "connect"} through it.
        </p>
      )}
      {groups.length > 0 && (
        <p>
          It can't be deleted while it's in{" "}
          {groups.length === 1 ? "gateway group" : "gateway groups"}{" "}
          {groups.map((g) => g.name).join(", ")}.
        </p>
      )}
    </ConfirmModal>
  );
}

/** A topology gateway as gatewayTarget takes it (kind and members are missing from an older API). */
function gatewayFields(g: Gateway) {
  return { ...g, kind: g.kind ?? "gateway", member_ids: g.member_ids ?? [] };
}
