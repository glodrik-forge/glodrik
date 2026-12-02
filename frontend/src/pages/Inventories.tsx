// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// An inventory's page, laid out as the template's: its details (what it holds, its recent changes), hosts, groups,
// own variables, sources, the jobs that ran on it (with its sources' syncs), permissions and statistics, each a tab
// (in the URL, ?tab=).
import { useCallback, useState } from "react";
import { Link } from "react-router";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import {
  Alert, Button, Dropdown, DropdownItem, DropdownList, Flex, MenuToggle, PageSection, Tab, Tabs, TabTitleText,
} from "@patternfly/react-core";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import { api, can, type Group, type Host, type Inventory } from "../api";
import { ChartTone } from "../charts";
import { useLoad } from "../components/useLoad";
import { SchedulesList } from "../components/SchedulesList";
import { PermissionsView } from "../components/Permissions";
import { DeleteInventoryModal } from "./InventoryList";
import { useOwners } from "../owners";
import { SourcesTab } from "./InventorySources";
import { NotificationsTab } from "../components/NotificationsCard";
import { GroupsTab, HostsTab, VariablesTab } from "./InventoryTabs";
import { useBreadcrumb } from "../breadcrumb";
import { Card, Row } from "../components/DetailCard";
import { History, useAuditLink } from "../components/History";
import "./project-detail.css";
import { KindTitle } from "../components/KindTitle";
import { LiveUpdates } from "../components/LiveUpdates";
import { JOBS_LIVE_MS, JobRunsTab } from "./JobRuns";
import { StatsTab } from "./ProjectStats";

const TABS = ["details", "hosts", "groups", "variables", "sources", "jobs", "schedules", "notifications", "permissions",
  "stats"] as const;
type TabKey = (typeof TABS)[number];

export function InventoryPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const inventory = useLoad((s) => api.get<Inventory>(`/inventories/${id}`, s), [id]);
  const owners = useOwners();
  const [menu, setMenu] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [live, setLive] = useState(true);
  const hosts = useLoad((s) => api.get<Host[]>(`/inventories/${id}/hosts`, s), [id]);
  const groups = useLoad((s) => api.get<Group[]>(`/inventories/${id}/groups`, s), [id]);
  const notice = (useLocation().state as { notice?: string } | null)?.notice;
  const [params, setParams] = useSearchParams();
  const tab: TabKey = (TABS as readonly string[]).includes(params.get("tab") ?? "") ? params.get("tab") as TabKey : "details";
  const setTab = (k: TabKey) => setParams(k === "details" ? {} : { tab: k }, { replace: true });
  // A sync or a removed source changes the hosts, groups and variables.
  const { reload: reloadHosts } = hosts;
  const { reload: reloadGroups } = groups;
  const { reload: reloadInventory } = inventory;
  const onChange = useCallback(() => { reloadHosts(); reloadGroups(); reloadInventory(); },
    [reloadHosts, reloadGroups, reloadInventory]);
  const inv = inventory.data;
  useBreadcrumb([{ label: inv?.name ?? "…" }]);
  const auditLink = useAuditLink(inv);
  const error = inventory.error ?? hosts.error ?? groups.error;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {inv && (
          <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }} gap={{ default: "gapMd" }}>
            <div className="glodrik-project-title">
              <KindTitle kind="inventory">{inv.name}</KindTitle>
              {inv.description && <p className="glodrik-project-description">{inv.description}</p>}
              <div className="glodrik-muted glodrik-project-path">Owner: {owners.ownerLabel(inv)}</div>
            </div>
            {(can(inv, "edit") || tab === "jobs") && (
              <Flex gap={{ default: "gapSm" }}>
                {tab === "jobs" && <LiveUpdates active={live} interval={JOBS_LIVE_MS} onToggle={() => setLive((v) => !v)} />}
                {can(inv, "edit") && <>
                <Button icon={<PencilAltIcon />} onClick={() => navigate(`/inventories/${inv.id}/edit`)}>Edit inventory</Button>
                <Dropdown isOpen={menu} onOpenChange={setMenu} popperProps={{ position: "end" }}
                  toggle={(ref) => (
                    <MenuToggle ref={ref} variant="plain" className="glodrik-kebab" aria-label="More actions" isExpanded={menu}
                      onClick={() => setMenu((o) => !o)}><EllipsisVIcon /></MenuToggle>
                  )}>
                  <DropdownList>
                    <DropdownItem isDanger onClick={() => { setMenu(false); setDeleting(true); }}>Delete inventory</DropdownItem>
                  </DropdownList>
                </Dropdown>
                </>}
              </Flex>
            )}
          </Flex>
        )}
        {deleting && inv && <DeleteInventoryModal inventory={inv} onClose={() => setDeleting(false)} onDone={() => navigate("/inventories")} />}
        {notice && <Alert variant="warning" isInline title={notice} className="pf-v6-u-my-sm" />}
        {inv && (
          <Tabs activeKey={tab} onSelect={(_e, k) => setTab(k as TabKey)} aria-label="Inventory">
            <Tab eventKey="details" title={<TabTitleText>Details</TabTitleText>} />
            <Tab eventKey="hosts" title={<TabTitleText>Hosts</TabTitleText>} />
            <Tab eventKey="groups" title={<TabTitleText>Groups</TabTitleText>} />
            <Tab eventKey="variables" title={<TabTitleText>Variables</TabTitleText>} />
            <Tab eventKey="sources" title={<TabTitleText>Sources</TabTitleText>} />
            <Tab eventKey="jobs" title={<TabTitleText>Jobs</TabTitleText>} />
            {inv.sources.length > 0 && <Tab eventKey="schedules" title={<TabTitleText>Schedules</TabTitleText>} />}
            {inv.sources.length > 0 && <Tab eventKey="notifications" title={<TabTitleText>Notifications</TabTitleText>} />}
            <Tab eventKey="permissions" title={<TabTitleText>Permissions</TabTitleText>} />
            <Tab eventKey="stats" title={<TabTitleText>Statistics</TabTitleText>} />
          </Tabs>
        )}
      </PageSection>
      <ChartTone tone="infra"><PageSection isFilled>
        {error && <Alert variant="danger" isInline title={error} className="pf-v6-u-mb-sm" />}
        {inv && tab === "details" && <InventoryDetails inventory={inv} auditLink={auditLink} />}
        {inv && tab === "hosts" && <HostsTab inventory={inv} hosts={hosts.data} onChange={onChange} />}
        {inv && tab === "groups" && <GroupsTab inventory={inv} groups={groups.data} onChange={onChange} />}
        {inv && tab === "variables" && <VariablesTab inventory={inv} onChange={reloadInventory} />}
        {inv && tab === "sources" && <SourcesTab inventory={inv} onSynced={onChange} />}
        {inv && tab === "jobs" && <JobRunsTab scope={{ kind: "inventory", inventory: inv }} live={live} />}
        {inv && tab === "stats" && <StatsTab scope={{ kind: "inventory", inventory: inv }} />}
        {inv && tab === "schedules" && <SchedulesList scope={{ kind: "inventory", id: inv.id }} mayCreate={can(inv, "use")}
          history={{ path: `/inventories/${inv.id}/history`, owner: "inventory", auditLink }} />}
        {inv && tab === "notifications"
          && <NotificationsTab scope={{ type: "inventory", id: inv.id }} organizationId={inv.organization_id} ownerTeam={inv.team_id} canEdit={can(inv, "edit")}
            history={{ path: `/inventories/${inv.id}/history`, owner: "inventory", auditLink }} />}
        {inv && tab === "permissions" && (
          <>
            <PermissionsView organizationName={owners.organizations.find((o) => o.id === inv.organization_id)?.name}
              scope={{ type: "inventory", id: inv.id, name: inv.name, organizationId: inv.organization_id, ownerTeam: inv.team_id,
                canAdmin: can(inv, "admin") }} />
            <History title="Recent changes" owner="inventory" path={`/inventories/${inv.id}/history?topic=access`} auditLink={auditLink} />
          </>
        )}
      </PageSection></ChartTone>
    </>
  );
}

/** The Details tab: what the inventory holds, each count opening its tab, then its recent changes (its own, its
 * hosts', groups' and sources', and its access). Name, owner and description are in the header: the form's only
 * fields. */
function InventoryDetails({ inventory: inv, auditLink }: { inventory: Inventory; auditLink: string | null }) {
  const vars = Object.keys(inv.vars).length;
  const sourced = inv.host_count - inv.manual_host_count;
  const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
  return (
    <>
      <div className="glodrik-card-grid glodrik-card-grid-even">
        <Card title="Contents">
          <Row term="Hosts">
            <Link to="?tab=hosts">{plural(inv.host_count, "host", "hosts")}</Link>
            {sourced > 0 && <span className="glodrik-muted">({inv.manual_host_count} by hand, {sourced} from sources)</span>}
          </Row>
          <Row term="Groups"><Link to="?tab=groups">{plural(inv.group_count, "group", "groups")}</Link></Row>
          <Row term="Variables"><Link to="?tab=variables">{plural(vars, "variable", "variables")}</Link></Row>
          <Row term="Sources"><Link to="?tab=sources">{plural(inv.sources.length, "source", "sources")}</Link></Row>
        </Card>
      </div>
      <History title="Recent changes" owner="inventory" path={`/inventories/${inv.id}/history`} auditLink={auditLink} />
    </>
  );
}
