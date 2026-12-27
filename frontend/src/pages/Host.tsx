// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A host's page (/inventories/:inv/hosts/:id), laid out as the template's: a header with its last result and Edit,
// and the tabs Details (charts, then cards), Groups, Variables, Facts, Jobs and Statistics (?tab=; HostTabs.tsx,
// HostFacts.tsx).

import {
  Alert,
  Button,
  Flex,
  PageSection,
  Tab,
  Tabs,
  TabTitleText,
  Tooltip,
} from "@patternfly/react-core";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  api,
  type Credential,
  can,
  type Gateway,
  type Group,
  type Host,
  type HostJob,
  type Inventory,
  type InventorySource,
  type SourceRef,
} from "../api";
import { CredentialLink } from "../components/CredentialIcon";
import { Card, Row } from "../components/DetailCard";
import { GatewayLink } from "../components/GatewayLink";
import { gatewayTarget } from "../gateways";
import "./project-detail.css";
import { useBreadcrumb } from "../breadcrumb";
import { ChartTone } from "../charts";
import { ErrorPage } from "../components/ErrorPage";
import { formatAgo, formatTime } from "../components/format";
import { History, useAuditLink } from "../components/History";
import { KindTitle } from "../components/KindTitle";
import { RunCommandsButton, useRunCommands } from "../components/RunCommands";
import { useLoad } from "../components/useLoad";
import { type Entry, outcomeOf } from "../entryRuns";
import { failedLoad } from "../errorPages";
import { hostGroups } from "../groups";
import { hostState } from "../sources";
import { EntryActivity, EntryJobsTab, EntryStatsTab, groupPage } from "./EntryTabs";
import { HostFactsTab } from "./HostFacts";
import { useZones, zoneName } from "./HostForm";
import { HostRequestTokenModal } from "./HostRequestToken";
import { HostGroupsTab, HostVariablesTab } from "./HostTabs";
import { HostSwitch, LastResultBadge, Origin } from "./InventoryTabs";

const TABS = ["details", "groups", "variables", "facts", "jobs", "stats"] as const; // the inventory's order, then the template's
type TabKey = (typeof TABS)[number];
type ConnectionKind = "credential" | "gateway" | "zone";
type SetOn = { id: string; source: SourceRef | null };
type Picked = { id: string; via: React.ReactNode };

/** A host's or group's own credential, gateway or worker zone: a source's, else the one set by hand. */
function setOn(x: Host | Group | undefined, k: ConnectionKind): SetOn | null {
  const sourced = x?.[`sourced_${k}`];
  if (sourced) return { id: sourced.id, source: sourced.source };
  const hand = x?.[`${k}_id`];
  return hand ? { id: hand, source: null } : null;
}

/** Where jobs connect to, with the port if the host sets one. */
const hostAddress = (h: Host) => (h.port ? `${h.address}:${h.port}` : h.address);

export function HostPage() {
  const { inv = "", id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const tab: TabKey = (TABS as readonly string[]).includes(params.get("tab") ?? "")
    ? (params.get("tab") as TabKey)
    : "details";
  const setTab = (k: TabKey) => setParams(k === "details" ? {} : { tab: k }, { replace: true });
  const inventory = useLoad((s) => api.get<Inventory>(`/inventories/${inv}`, s), [inv]);
  const runCommands = useRunCommands();
  const host = useLoad((s) => api.get<Host>(`/inventories/${inv}/hosts/${id}`, s), [inv, id]);
  const last = useLoad(
    (s) => api.get<HostJob[]>(`/inventories/${inv}/hosts/${id}/jobs?limit=1`, s),
    [inv, id],
  );
  const groups = useLoad((s) => api.get<Group[]>(`/inventories/${inv}/groups`, s), [inv]);
  const sources = useLoad(
    (s) => api.get<InventorySource[]>(`/inventories/${inv}/sources`, s),
    [inv],
  );
  const navigate = useNavigate();
  const [now] = useState(Date.now);
  const [toggleError, setToggleError] = useState<string | null>(null);
  const [makingToken, setMakingToken] = useState(false);
  const h = host.data;
  const entry: Entry | undefined = h && { kind: "host", inventory: inv, host: h };
  useBreadcrumb([
    { label: inventory.data?.name ?? "…", to: `/inventories/${inv}` },
    { label: h?.name ?? "…" },
  ]);
  const auditLink = useAuditLink(
    h && inventory.data
      ? { id: h.id, name: h.name, organization_id: inventory.data.organization_id }
      : null,
  );
  const inGroups = useMemo(
    () => (h ? hostGroups(h.name, groups.data ?? []) : []),
    [h, groups.data],
  );
  const newest = last.data?.[0];
  const error = inventory.error ?? host.error ?? groups.error ?? toggleError;
  async function setEnabled(enabled: boolean) {
    setToggleError(null);
    try {
      await api.patch(`/inventories/${inv}/hosts/${id}`, { enabled });
      host.reload();
    } catch (e) {
      setToggleError(e instanceof Error ? e.message : String(e));
    }
  }
  // The credential, gateway and worker zone its jobs use, as the API and worker pick them
  // (inventories.connections_in_effect, spec.resolve, zones.host_zones): its own (a source's beats the one set by
  // hand), else the last of its groups' in Ansible's order, else its sources' default (not for zones: a source's
  // zone is where its syncs run); a credential then falls back to the inventory's (a source's "all") or the job's
  // (the template's or a default), a gateway and a zone to the inventory's.
  const pick = (k: ConnectionKind): Picked | null => {
    const own = setOn(h, k);
    if (own) return { ...own, via: own.source ? <>from source {own.source.name}</> : null };
    const g = [...inGroups].reverse().find((x) => setOn(x.group, k));
    if (g) {
      return {
        id: (setOn(g.group, k) as SetOn).id,
        via: (
          <>
            from group <Link to={groupPage(inv, g.group)}>{g.group.name}</Link>
          </>
        ),
      };
    }
    const d =
      k === "zone"
        ? undefined
        : [...(h?.sources ?? [])]
            .reverse()
            .map((r) => sources.data?.find((x) => x.id === r.id))
            .find((x) => x?.[`${k}_id`]);
    if (d && k !== "zone")
      return { id: d[`${k}_id`] as string, via: <>default of source {d.name}</> };
    const whole = inventory.data;
    const sourced = whole?.[`sourced_${k}`];
    if (sourced)
      return { id: sourced.id, via: <>from the inventory, source {sourced.source.name}</> };
    const hand = k === "credential" ? null : whole?.[`${k}_id`];
    if (hand) return { id: hand, via: "from the inventory" };
    return null;
  };
  const credPick = pick("credential"),
    gwPick = pick("gateway"),
    zonePick = pick("zone");
  const zones = useZones();
  const credId = credPick?.id ?? null,
    gwId = gwPick?.id ?? null;
  const cred = useLoad(
    (s) =>
      credId
        ? api.get<Credential>(`/credentials/${credId}`, s).catch(() => null)
        : Promise.resolve(undefined),
    [credId],
  );
  const gw = useLoad(
    (s) =>
      gwId
        ? api.get<Gateway>(`/gateways/${gwId}`, s).catch(() => null)
        : Promise.resolve(undefined),
    [gwId],
  );
  const none = (text: string) => <span className="glodrik-muted">{text}</span>;
  const noneBadge = (title?: string) => (
    <span className="glodrik-badge glodrik-badge-compact glodrik-badge-neutral" title={title}>
      None
    </span>
  );
  const from = (p: Picked | null) => p?.via && <span className="glodrik-muted"> · {p.via}</span>;
  const edit =
    h && can(inventory.data, "edit")
      ? () => navigate(`/inventories/${inv}/hosts/${h.id}/edit`)
      : undefined;
  const failed = failedLoad(inventory, host);
  if (failed) return <ErrorPage {...failed} />;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {error && <Alert variant="danger" isInline title={error} className="pf-v6-u-my-sm" />}
        {h && (
          <Flex
            justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }}
            gap={{ default: "gapMd" }}
          >
            <div className="glodrik-project-title">
              <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }}>
                <KindTitle kind="host">{h.name}</KindTitle>
                {hostState(h) !== "on" && <span className="glodrik-tag">Disabled</span>}
                {newest && (
                  <LastResultBadge
                    host={h.name}
                    result={{
                      result: outcomeOf(newest),
                      job_id: newest.job.id,
                      job_number: newest.job.number,
                    }}
                  />
                )}
              </Flex>
              <div className="glodrik-muted glodrik-project-path">
                Inventory:{" "}
                <Link to={`/inventories/${inv}`} className="glodrik-folder-link glodrik-inline">
                  {inventory.data?.name ?? "…"}
                </Link>
              </div>
            </div>
            <div className="glodrik-project-actions">
              <Flex
                gap={{ default: "gapSm" }}
                justifyContent={{ default: "justifyContentFlexEnd" }}
              >
                {inventory.data && (
                  <RunCommandsButton
                    inventories={[inventory.data]}
                    names={[h.name]}
                    runCommands={runCommands}
                    variant="primary"
                  />
                )}
                {edit && (
                  <Button variant="secondary" icon={<PencilAltIcon />} onClick={edit}>
                    Edit host
                  </Button>
                )}
              </Flex>
              <div className="glodrik-muted glodrik-project-last">
                {newest ? (
                  <>
                    Last job{" "}
                    <Tooltip content={formatTime(newest.job.created_at)}>
                      <span tabIndex={0}>{formatAgo(newest.job.created_at)}</span>
                    </Tooltip>
                    {" · "}
                    <span className="glodrik-mono">{hostAddress(h)}</span>
                  </>
                ) : (
                  last.data && (
                    <>
                      No jobs yet · <span className="glodrik-mono">{hostAddress(h)}</span>
                    </>
                  )
                )}
              </div>
            </div>
          </Flex>
        )}
        {h && (
          <Tabs
            activeKey={tab}
            onSelect={(_e, k) => setTab(k as TabKey)}
            aria-label="Host"
            className="glodrik-project-tabs"
          >
            <Tab eventKey="details" title={<TabTitleText>Details</TabTitleText>} />
            <Tab eventKey="groups" title={<TabTitleText>Groups</TabTitleText>} />
            <Tab eventKey="variables" title={<TabTitleText>Variables</TabTitleText>} />
            <Tab eventKey="facts" title={<TabTitleText>Facts</TabTitleText>} />
            <Tab eventKey="jobs" title={<TabTitleText>Jobs</TabTitleText>} />
            <Tab eventKey="stats" title={<TabTitleText>Statistics</TabTitleText>} />
          </Tabs>
        )}
        {runCommands.dialog}
      </PageSection>
      {h && (
        <ChartTone tone="infra">
          <PageSection isFilled>
            {tab === "details" && (
              <div className="glodrik-project-details" key={h.id}>
                <EntryActivity e={entry!} now={now} />
                {/* The form's sections as cards, in its order. */}
                <div className="glodrik-card-grid glodrik-card-grid-even">
                  <Card title="General" onEdit={edit}>
                    <Row term="Address">
                      <span className="glodrik-mono">{h.address}</span>
                    </Row>
                    <Row term="Port">
                      {h.port ??
                        none("From its groups or credential, else the connection's default")}
                    </Row>
                    <Row term="From">
                      <Origin manual={h.manual} sources={h.sources} />
                    </Row>
                    <Row term="Enabled">
                      <HostSwitch
                        host={h}
                        mayEdit={can(inventory.data, "edit")}
                        onToggle={(on) => void setEnabled(on)}
                      />
                    </Row>
                    <Row term="Host request token">
                      <span>
                        {h.host_request_token ? "Set" : "None"}
                        {can(inventory.data, "edit") && (
                          <>
                            {" · "}
                            <Button variant="link" isInline onClick={() => setMakingToken(true)}>
                              New token
                            </Button>
                          </>
                        )}
                      </span>
                    </Row>
                  </Card>
                  <Card title="Connection" onEdit={edit}>
                    <Row term="Machine credential">
                      {cred.data ? (
                        <>
                          <CredentialLink c={cred.data} />
                          {from(credPick)}
                        </>
                      ) : cred.data === null ? (
                        <>
                          {none("not visible to you")}
                          {from(credPick)}
                        </>
                      ) : credId ? (
                        "…"
                      ) : (
                        noneBadge(
                          "Jobs use the template's, else its team's or organization's default",
                        )
                      )}
                    </Row>
                    <Row term="Gateway">
                      {gw.data ? (
                        <span>
                          <GatewayLink g={gw.data} />{" "}
                          <span
                            className={
                              gw.data.kind === "group"
                                ? "glodrik-muted"
                                : "glodrik-mono glodrik-muted"
                            }
                          >
                            {gw.data.kind === "group" ? gatewayTarget(gw.data) : gw.data.address}
                          </span>
                          {from(gwPick)}
                        </span>
                      ) : gw.data === null ? (
                        <>
                          {none("not visible to you")}
                          {from(gwPick)}
                        </>
                      ) : gwId ? (
                        "…"
                      ) : (
                        noneBadge()
                      )}
                    </Row>
                    {(zonePick || !!zones.data?.length) && (
                      <Row term="Worker zone">
                        {zoneName(zones.data, zonePick?.id)}
                        {from(zonePick)}
                      </Row>
                    )}
                  </Card>
                </div>
                <History
                  title="Recent changes"
                  owner="host"
                  path={`/inventories/${inv}/hosts/${h.id}/history`}
                  auditLink={auditLink}
                />
              </div>
            )}
            {tab === "groups" && groups.data && inventory.data && (
              <HostGroupsTab
                inventory={inventory.data}
                host={h}
                groups={groups.data}
                inGroups={inGroups}
                onChange={groups.reload}
              />
            )}
            {tab === "variables" && inventory.data && groups.data && (
              <HostVariablesTab inventory={inventory.data} host={h} groups={inGroups} />
            )}
            {tab === "facts" && inventory.data && (
              <HostFactsTab inventory={inventory.data} host={h} />
            )}
            {tab === "jobs" && <EntryJobsTab e={entry!} />}
            {tab === "stats" && <EntryStatsTab e={entry!} />}
          </PageSection>
        </ChartTone>
      )}
      {makingToken && h && (
        <HostRequestTokenModal
          inventoryId={inv}
          host={h}
          onClose={() => setMakingToken(false)}
          onMade={host.reload}
        />
      )}
    </>
  );
}
