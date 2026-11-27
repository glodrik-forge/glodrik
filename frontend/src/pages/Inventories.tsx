// An inventory's page: its hosts, groups, own variables and sources, each a tab (in the URL, ?tab=).
import { useCallback, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import {
  Alert, Button, Flex, PageSection, Tab, Tabs, TabTitleText, Title,
} from "@patternfly/react-core";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import { api, can, type Group, type Host, type Inventory } from "../api";
import { useLoad } from "../components/useLoad";
import { SchedulesList } from "../components/SchedulesList";
import { AccessModal } from "../components/Access";
import { useOwners } from "../owners";
import { SourcesTab } from "./InventorySources";
import { NotificationsTab } from "../components/NotificationsCard";
import { GroupsTab, HostsTab, VariablesTab } from "./InventoryTabs";
import { useBreadcrumb } from "../breadcrumb";

const TABS = ["hosts", "groups", "variables", "sources", "schedules", "notifications"] as const;
type TabKey = (typeof TABS)[number];

export function InventoryPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const inventory = useLoad((s) => api.get<Inventory>(`/inventories/${id}`, s), [id]);
  const owners = useOwners();
  const [access, setAccess] = useState(false);
  const hosts = useLoad((s) => api.get<Host[]>(`/inventories/${id}/hosts`, s), [id]);
  const groups = useLoad((s) => api.get<Group[]>(`/inventories/${id}/groups`, s), [id]);
  const notice = (useLocation().state as { notice?: string } | null)?.notice;
  const [params, setParams] = useSearchParams();
  const tab: TabKey = (TABS as readonly string[]).includes(params.get("tab") ?? "") ? params.get("tab") as TabKey : "hosts";
  const setTab = (k: TabKey) => setParams(k === "hosts" ? {} : { tab: k }, { replace: true });
  // A sync or a removed source changes the hosts, groups and variables.
  const { reload: reloadHosts } = hosts;
  const { reload: reloadGroups } = groups;
  const { reload: reloadInventory } = inventory;
  const onChange = useCallback(() => { reloadHosts(); reloadGroups(); reloadInventory(); },
    [reloadHosts, reloadGroups, reloadInventory]);
  const inv = inventory.data;
  useBreadcrumb([{ label: inv?.name ?? "…" }]);
  const count = (n: number | undefined) => <span className="glodrik-count-chip">{n ?? "…"}</span>;
  const error = inventory.error ?? hosts.error ?? groups.error;
  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }}>
          <Title headingLevel="h1">{inv?.name ?? "Inventory"}</Title>
          {inv && (
            <Flex gap={{ default: "gapSm" }}>
              <Button variant="secondary" onClick={() => setAccess(true)}>Access</Button>
              {can(inv, "edit") && <Button icon={<PencilAltIcon />} onClick={() => navigate(`/inventories/${inv.id}/edit`)}>Edit inventory</Button>}
            </Flex>
          )}
        </Flex>
        {inv && <p className="glodrik-muted">Owner: {owners.ownerLabel(inv)}</p>}
        {inv?.description && <p>{inv.description}</p>}
        {access && inv && (
          <AccessModal onClose={() => setAccess(false)}
            scopeNames={{ ...Object.fromEntries(owners.organizations.map((o) => [o.id, o.name])),
              ...Object.fromEntries(owners.teams.map((t) => [t.id, t.name])) }}
            scope={{ type: "inventory", id: id, name: inv.name, organizationId: inv.organization_id,
              canAdmin: can(inv, "admin") }} />
        )}
        {notice && <Alert variant="warning" isInline title={notice} className="pf-v6-u-my-sm" />}
        {inv && (
          <Tabs activeKey={tab} onSelect={(_e, k) => setTab(k as TabKey)} aria-label="Inventory">
            <Tab eventKey="hosts" title={<TabTitleText>Hosts {count(hosts.data?.length ?? inv.host_count)}</TabTitleText>} />
            <Tab eventKey="groups" title={<TabTitleText>Groups {count(groups.data?.length ?? inv.group_count)}</TabTitleText>} />
            <Tab eventKey="variables" title={<TabTitleText>Variables</TabTitleText>} />
            <Tab eventKey="sources" title={<TabTitleText>Sources {count(inv.sources.length)}</TabTitleText>} />
            {inv.sources.length > 0 && <Tab eventKey="schedules" title={<TabTitleText>Schedules</TabTitleText>} />}
            {inv.sources.length > 0 && <Tab eventKey="notifications" title={<TabTitleText>Notifications</TabTitleText>} />}
          </Tabs>
        )}
      </PageSection>
      <PageSection isFilled>
        {error && <Alert variant="danger" isInline title={error} className="pf-v6-u-mb-sm" />}
        {inv && tab === "hosts" && <HostsTab inventory={inv} hosts={hosts.data} onChange={onChange} />}
        {inv && tab === "groups" && <GroupsTab inventory={inv} groups={groups.data} onChange={onChange} />}
        {inv && tab === "variables" && <VariablesTab inventory={inv} onChange={reloadInventory} />}
        {inv && tab === "sources" && <SourcesTab inventory={inv} onSynced={onChange} />}
        {inv && tab === "schedules" && <SchedulesList scope={{ kind: "inventory", id: inv.id }} mayCreate={can(inv, "use")} />}
        {inv && tab === "notifications"
          && <NotificationsTab scope={{ type: "inventory", id: inv.id }} organizationId={inv.organization_id} canEdit={can(inv, "edit")} />}
      </PageSection>
    </>
  );
}
