// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// An inventory's page, laid out as the template's: its details (what it holds, its recent changes), hosts, groups,
// own variables, sources, the jobs that ran on it (with its sources' syncs), permissions and statistics, each a tab
// (in the URL, ?tab=).

import {
  Alert,
  Button,
  Dropdown,
  DropdownItem,
  DropdownList,
  Flex,
  MenuToggle,
  PageSection,
  Tab,
  Tabs,
  TabTitleText,
} from "@patternfly/react-core";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useCallback, useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import {
  api,
  type Credential,
  can,
  type Gateway,
  type Group,
  type Host,
  type Inventory,
  type InventoryUsage,
} from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { ChartTone } from "../charts";
import { CopyModal } from "../components/CopyModal";
import { Card, KindLink, Row } from "../components/DetailCard";
import { History, useAuditLink } from "../components/History";
import { NotificationsTab } from "../components/NotificationsCard";
import { PermissionsView } from "../components/Permissions";
import { SchedulesList } from "../components/SchedulesList";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { useOwners } from "../owners";
import { DeleteInventoryModal } from "./InventoryList";
import { SourcesTab } from "./InventorySources";
import { GroupsTab, HostsTab, VariablesTab } from "./InventoryTabs";
import "./project-detail.css";
import { CredentialLink } from "../components/CredentialIcon";
import { ErrorPage } from "../components/ErrorPage";
import { GatewayLink } from "../components/GatewayLink";
import { KindTitle } from "../components/KindTitle";
import { LiveUpdates } from "../components/LiveUpdates";
import { SyncStatus } from "../components/ProjectStatus";
import { RunCommandsButton, useRunCommands } from "../components/RunCommands";
import { LIVE_REFRESH_MS, SYNC_REFRESH_MS, useLiveRefresh } from "../components/useLiveRefresh";
import { failedLoad } from "../errorPages";
import { INVENTORY_STATE_LABELS, inventorySyncState } from "../sources";
import { DetailsActivity } from "./DetailsActivity";
import { useZones, zoneName } from "./HostForm";
import { JOBS_LIVE_MS, JobRunsTab } from "./JobRuns";
import { StatsTab } from "./ProjectStats";

const TABS = [
  "details",
  "hosts",
  "groups",
  "variables",
  "sources",
  "jobs",
  "schedules",
  "notifications",
  "permissions",
  "stats",
] as const;
type TabKey = (typeof TABS)[number];

export function InventoryPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const inventory = useLoad((s) => api.get<Inventory>(`/inventories/${id}`, s), [id]);
  const owners = useOwners();
  const [menu, setMenu] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [copying, setCopying] = useState(false);
  const [live, setLive] = useState(true);
  const runCommands = useRunCommands();
  const hosts = useLoad((s) => api.get<Host[]>(`/inventories/${id}/hosts`, s), [id]);
  const groups = useLoad((s) => api.get<Group[]>(`/inventories/${id}/groups`, s), [id]);
  const notice = (useLocation().state as { notice?: string } | null)?.notice;
  const [params, setParams] = useSearchParams();
  const tab: TabKey = (TABS as readonly string[]).includes(params.get("tab") ?? "")
    ? (params.get("tab") as TabKey)
    : "details";
  const setTab = (k: TabKey) => setParams(k === "details" ? {} : { tab: k }, { replace: true });
  // A sync or a removed source changes the hosts, groups and variables.
  const { reload: reloadHosts } = hosts;
  const { reload: reloadGroups } = groups;
  const { reload: reloadInventory } = inventory;
  const onChange = useCallback(() => {
    reloadHosts();
    reloadGroups();
    reloadInventory();
  }, [reloadHosts, reloadGroups, reloadInventory]);
  const inv = inventory.data;
  const state = inv ? inventorySyncState(inv) : "none";
  const interval = state === "syncing" ? SYNC_REFRESH_MS : LIVE_REFRESH_MS;
  // Live on Details (its counts and charts), Sources and Jobs (its own); the tabs load their hosts and groups.
  const showLive =
    tab === "jobs" || tab === "details" || (tab === "sources" && !!inv?.sources.length);
  const [now, setNow] = useState(Date.now);
  useLiveRefresh(live && showLive && tab !== "jobs", interval, () => {
    reloadInventory();
    setNow(Date.now());
  });
  // A sync that ends changes the hosts and groups: loaded again then, on whichever tab.
  const syncing = state === "syncing";
  useEffect(() => {
    if (syncing) return onChange;
  }, [syncing, onChange]);
  useBreadcrumb([{ label: inv?.name ?? "…" }]);
  const auditLink = useAuditLink(inv);
  const error = inventory.error ?? hosts.error ?? groups.error;
  const failed = failedLoad(inventory);
  if (failed) return <ErrorPage {...failed} />;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {inv && (
          <Flex
            justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }}
            gap={{ default: "gapMd" }}
          >
            <div className="glodrik-project-title">
              <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }}>
                <KindTitle kind="inventory">{inv.name}</KindTitle>
                <SyncStatus
                  state={state === "none" ? "local" : state}
                  label={INVENTORY_STATE_LABELS[state]}
                />
              </Flex>
              {inv.description && <p className="glodrik-project-description">{inv.description}</p>}
              <div className="glodrik-muted glodrik-project-path">
                Owner: {owners.ownerLabel(inv)}
              </div>
            </div>
            <Flex
              gap={{ default: "gapSm" }}
              alignItems={{ default: "alignItemsCenter" }}
              flexWrap={{ default: "wrap" }}
            >
              {showLive && (
                <LiveUpdates
                  active={live}
                  interval={tab === "jobs" ? JOBS_LIVE_MS : interval}
                  onToggle={() => setLive((v) => !v)}
                />
              )}
              <RunCommandsButton
                inventories={[inv]}
                runCommands={runCommands}
                variant={can(inv, "edit") ? "secondary" : "primary"}
              />
              {can(inv, "edit") && (
                <>
                  <Button
                    icon={<PencilAltIcon />}
                    onClick={() => navigate(`/inventories/${inv.id}/edit`)}
                  >
                    Edit inventory
                  </Button>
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
                        onClick={() => {
                          setMenu(false);
                          setCopying(true);
                        }}
                      >
                        Copy inventory
                      </DropdownItem>
                      <DropdownItem
                        isDanger
                        onClick={() => {
                          setMenu(false);
                          setDeleting(true);
                        }}
                      >
                        Delete inventory
                      </DropdownItem>
                    </DropdownList>
                  </Dropdown>
                </>
              )}
            </Flex>
          </Flex>
        )}
        {runCommands.dialog}
        {copying && inv && (
          <CopyModal kind="inventory" item={inv} onClose={() => setCopying(false)} />
        )}
        {deleting && inv && (
          <DeleteInventoryModal
            inventory={inv}
            onClose={() => setDeleting(false)}
            onDone={() => navigate("/inventories")}
          />
        )}
        {notice && <Alert variant="warning" isInline title={notice} className="pf-v6-u-my-sm" />}
        {inv && (
          <Tabs activeKey={tab} onSelect={(_e, k) => setTab(k as TabKey)} aria-label="Inventory">
            <Tab eventKey="details" title={<TabTitleText>Details</TabTitleText>} />
            <Tab eventKey="hosts" title={<TabTitleText>Hosts</TabTitleText>} />
            <Tab eventKey="groups" title={<TabTitleText>Groups</TabTitleText>} />
            <Tab eventKey="variables" title={<TabTitleText>Variables</TabTitleText>} />
            <Tab eventKey="sources" title={<TabTitleText>Sources</TabTitleText>} />
            <Tab eventKey="jobs" title={<TabTitleText>Jobs</TabTitleText>} />
            {inv.sources.length > 0 && (
              <Tab eventKey="schedules" title={<TabTitleText>Schedules</TabTitleText>} />
            )}
            {inv.sources.length > 0 && (
              <Tab eventKey="notifications" title={<TabTitleText>Notifications</TabTitleText>} />
            )}
            <Tab eventKey="permissions" title={<TabTitleText>Permissions</TabTitleText>} />
            <Tab eventKey="stats" title={<TabTitleText>Statistics</TabTitleText>} />
          </Tabs>
        )}
      </PageSection>
      <ChartTone tone="infra">
        <PageSection isFilled>
          {error && <Alert variant="danger" isInline title={error} className="pf-v6-u-mb-sm" />}
          {inv && tab === "details" && (
            <InventoryDetails inventory={inv} auditLink={auditLink} now={now} />
          )}
          {inv && tab === "hosts" && (
            <HostsTab
              inventory={inv}
              hosts={hosts.data}
              onChange={onChange}
              runCommands={runCommands}
            />
          )}
          {inv && tab === "groups" && (
            <GroupsTab
              inventory={inv}
              groups={groups.data}
              onChange={onChange}
              runCommands={runCommands}
            />
          )}
          {inv && tab === "variables" && <VariablesTab inventory={inv} />}
          {inv && tab === "sources" && (
            <SourcesTab inventory={inv} onSynced={onChange} live={live} />
          )}
          {inv && tab === "jobs" && (
            <JobRunsTab scope={{ kind: "inventory", inventory: inv }} live={live} />
          )}
          {inv && tab === "stats" && <StatsTab scope={{ kind: "inventory", inventory: inv }} />}
          {inv && tab === "schedules" && (
            <SchedulesList
              scope={{ kind: "inventory", id: inv.id }}
              mayCreate={can(inv, "use")}
              history={{ path: `/inventories/${inv.id}/history`, owner: "inventory", auditLink }}
            />
          )}
          {inv && tab === "notifications" && (
            <NotificationsTab
              scope={{ type: "inventory", id: inv.id }}
              organizationId={inv.organization_id}
              ownerTeam={inv.team_id}
              canEdit={can(inv, "edit")}
              history={{ path: `/inventories/${inv.id}/history`, owner: "inventory", auditLink }}
            />
          )}
          {inv && tab === "permissions" && (
            <>
              <PermissionsView
                organizationName={
                  owners.organizations.find((o) => o.id === inv.organization_id)?.name
                }
                scope={{
                  type: "inventory",
                  id: inv.id,
                  name: inv.name,
                  organizationId: inv.organization_id,
                  ownerTeam: inv.team_id,
                  canAdmin: can(inv, "admin"),
                }}
              />
              <History
                title="Recent changes"
                owner="inventory"
                path={`/inventories/${inv.id}/history?topic=access`}
                auditLink={auditLink}
              />
            </>
          )}
        </PageSection>
      </ChartTone>
    </>
  );
}

/** The Details tab, as a project's: its sources' syncs and the jobs using it of the last 30 days (DetailsActivity),
 * what the inventory holds (each count opening its tab) beside the templates using it, then its recent changes (its
 * own, its hosts', groups' and sources', and its access). Name, owner and description are in the header: the form's
 * only fields. */
function InventoryDetails({
  inventory: inv,
  auditLink,
  now,
}: {
  inventory: Inventory;
  auditLink: string | null;
  now: number;
}) {
  const vars = Object.keys(inv.vars).length;
  const sourced = inv.host_count - inv.manual_host_count;
  const zones = useZones();
  const zoneId = inv.sourced_zone?.id ?? inv.zone_id;
  const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
  return (
    <div className="glodrik-project-details">
      <DetailsActivity of="inventory" id={inv.id} syncs={inv.sources.length > 0} now={now} />
      <div className="glodrik-card-grid glodrik-card-grid-even">
        <Card title="Contents">
          <Row term="Hosts">
            <Link to="?tab=hosts">{plural(inv.host_count, "host", "hosts")}</Link>
            {sourced > 0 && (
              <span className="glodrik-muted">
                ({inv.manual_host_count} direct, {sourced} from sources)
              </span>
            )}
            {inv.disabled_host_count > 0 && (
              <>
                {" "}
                <span className="glodrik-tag">{inv.disabled_host_count} disabled</span>
              </>
            )}
          </Row>
          <Row term="Groups">
            <Link to="?tab=groups">{plural(inv.group_count, "group", "groups")}</Link>
          </Row>
          <Row term="Variables">
            <Link to="?tab=variables">{plural(vars, "variable", "variables")}</Link>
          </Row>
          <Row term="Sources">
            <Link to="?tab=sources">{plural(inv.sources.length, "source", "sources")}</Link>
          </Row>
          {inv.sourced_credential && (
            <Row term="Machine credential">
              <InventoryCredential id={inv.sourced_credential.id} />
              <span className="glodrik-muted">
                {" "}
                · from source {inv.sourced_credential.source.name}
              </span>
            </Row>
          )}
          <Row term="Gateway">
            <InventoryGateway id={inv.sourced_gateway?.id ?? inv.gateway_id} />
            {inv.sourced_gateway && (
              <span className="glodrik-muted">
                {" "}
                · from source {inv.sourced_gateway.source.name}
              </span>
            )}
          </Row>
          {(zoneId || !!zones.data?.length) && (
            <Row term="Worker zone">
              {zoneName(zones.data, zoneId)}
              {inv.sourced_zone && (
                <span className="glodrik-muted"> · from source {inv.sourced_zone.source.name}</span>
              )}
            </Row>
          )}
        </Card>
        <UsedBy inventory={inv} now={now} />
      </div>
      <History
        title="Recent changes"
        owner="inventory"
        path={`/inventories/${inv.id}/history`}
        auditLink={auditLink}
        refresh={now}
      />
    </div>
  );
}

/** The templates using the inventory (GET /inventories/{id}/usage), as an environment's Used by: while any does, it
 * can't be deleted. */
function UsedBy({ inventory: inv, now }: { inventory: Inventory; now: number }) {
  const usage = useLoad(
    (s) => api.get<InventoryUsage>(`/inventories/${inv.id}/usage`, s),
    [inv.id, now],
  );
  const uses = usage.data?.uses ?? [];
  const { sorted, th } = useSort(uses, { template: (u) => u.name, playbook: (u) => u.playbook });
  const hidden = usage.data?.hidden ?? 0;
  return (
    <Card
      title="Used by"
      subtitle={
        hidden ? `and ${hidden} template${hidden === 1 ? "" : "s"} you can't see` : undefined
      }
      after={
        uses.length > 0 && (
          <Table aria-label="Used by" variant="compact">
            <Thead>
              <Tr>
                <Th sort={th("template")}>Template</Th>
                <Th sort={th("playbook")}>Playbook</Th>
              </Tr>
            </Thead>
            <Tbody>
              {sorted.map((u) => (
                <Tr key={u.id}>
                  <Td dataLabel="Template">
                    <KindLink kind="template" to={`/templates/${u.id}`}>
                      {u.name}
                    </KindLink>
                  </Td>
                  <Td dataLabel="Playbook" className="glodrik-mono">
                    {u.playbook}
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )
      }
    >
      {usage.error ? (
        <Row term="Templates">
          <span className="glodrik-danger-text">{usage.error}</span>
        </Row>
      ) : usage.data && !uses.length ? (
        <Row term="Templates">
          <span className="glodrik-muted">
            {hidden ? "None you can see" : "No template uses it yet"}
          </span>
        </Row>
      ) : undefined}
    </Card>
  );
}

/** The inventory's gateway, for hosts that get none from themselves or their groups. */
/** The inventory's machine credential, from a source's "all" variables. */
function InventoryCredential({ id }: { id: string }) {
  const cred = useLoad((s) => api.get<Credential>(`/credentials/${id}`, s).catch(() => null), [id]);
  if (cred.data === null) return <span className="glodrik-muted">not visible to you</span>;
  return cred.data ? <CredentialLink c={cred.data} /> : <>…</>;
}

function InventoryGateway({ id }: { id: string | null }) {
  const gw = useLoad(
    (s) =>
      id ? api.get<Gateway>(`/gateways/${id}`, s).catch(() => null) : Promise.resolve(undefined),
    [id],
  );
  if (!id) return <span className="glodrik-muted">None</span>;
  if (gw.data === null) return <span className="glodrik-muted">not visible to you</span>;
  return gw.data ? <GatewayLink g={gw.data} /> : <>…</>;
}
