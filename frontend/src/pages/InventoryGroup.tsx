// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// An inventory group's page (/inventories/:inv/groups/:id), laid out as a host's: a header with its hosts' last
// result and Edit, and the tabs Details (charts, then cards), Hosts, Groups (its parents and children), Variables,
// Jobs and Statistics (?tab=; EntryTabs.tsx).

import {
  Alert,
  Button,
  Flex,
  PageSection,
  Tab,
  Tabs,
  TabTitleText,
  Title,
  Tooltip,
} from "@patternfly/react-core";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  api,
  type Credential,
  can,
  type Gateway,
  type Group,
  type GroupJob,
  type Host,
  type Inventory,
  type SourcedRef,
} from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { ChartTone } from "../charts";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { CredentialLink } from "../components/CredentialIcon";
import { Card, KindLink, Row } from "../components/DetailCard";
import { formatAgo, formatTime } from "../components/format";
import { GatewayLink } from "../components/GatewayLink";
import { History, useAuditLink } from "../components/History";
import { KindTitle } from "../components/KindTitle";
import { RowMenu } from "../components/RowMenu";
import { RunCommandsButton, useRunCommands } from "../components/RunCommands";
import { usePaging } from "../components/TableFooter";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { VarsBlock } from "../components/VarsBlock";
import { type Entry, outcomeOf } from "../entryRuns";
import { gatewayTarget } from "../gateways";
import { groupAncestors, groupHosts, type HostGroup } from "../groups";
import {
  AddMemberDialog,
  EntryActivity,
  EntryJobsTab,
  EntryStatsTab,
  groupPage,
  MemberPanel,
  setMembers,
  withMember,
} from "./EntryTabs";
import { MembershipOrigin } from "./HostTabs";
import { LastResultBadge, Origin } from "./InventoryTabs";
import "./project-detail.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";
import { useZones, zoneName } from "./HostForm";

const TABS = ["details", "hosts", "groups", "variables", "jobs", "stats"] as const; // the inventory's order, then the template's
type TabKey = (typeof TABS)[number];

/** The groups below a group, at any depth: they can't become its parents. */
function descendants(group: Group, groups: Group[]): Set<string> {
  const byName = new Map(groups.map((g) => [g.name, g]));
  const out = new Set<string>();
  const todo = [...group.children];
  while (todo.length) {
    const n = todo.pop()!;
    if (out.has(n)) continue;
    out.add(n);
    todo.push(...(byName.get(n)?.children ?? []));
  }
  return out;
}

export function InventoryGroupPage() {
  const { inv = "", id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const tab: TabKey = (TABS as readonly string[]).includes(params.get("tab") ?? "")
    ? (params.get("tab") as TabKey)
    : "details";
  const setTab = (k: TabKey) => setParams(k === "details" ? {} : { tab: k }, { replace: true });
  const navigate = useNavigate();
  const inventory = useLoad((s) => api.get<Inventory>(`/inventories/${inv}`, s), [inv]);
  const runCommands = useRunCommands();
  const groups = useLoad((s) => api.get<Group[]>(`/inventories/${inv}/groups`, s), [inv]);
  const hosts = useLoad((s) => api.get<Host[]>(`/inventories/${inv}/hosts`, s), [inv]);
  const last = useLoad(
    (s) => api.get<GroupJob[]>(`/inventories/${inv}/groups/${id}/jobs?limit=1`, s),
    [inv, id],
  );
  const [now] = useState(Date.now);
  const all = groups.data;
  const g = all?.find((x) => x.id === id);
  useBreadcrumb([
    { label: inventory.data?.name ?? "…", to: `/inventories/${inv}?tab=groups` },
    { label: g?.name ?? "…" },
  ]);
  const auditLink = useAuditLink(
    g && inventory.data
      ? { id: g.id, name: g.name, organization_id: inventory.data.organization_id }
      : null,
  );
  const parents = useMemo(() => (g && all ? groupAncestors(g.name, all) : []), [g, all]);
  const members = useMemo(() => (g && all ? groupHosts(g, all) : []), [g, all]);
  const entry: Entry | undefined = g && { kind: "group", inventory: inv, group: g };
  const newest = last.data?.[0];
  // A source's (glodrik_credential, glodrik_gateway, glodrik_zone) beats the one set by hand.
  const credId = g?.sourced_credential?.id ?? g?.credential_id,
    gwId = g?.sourced_gateway?.id ?? g?.gateway_id,
    zoneId = g?.sourced_zone?.id ?? g?.zone_id;
  const zones = useZones();
  const fromSource = (x: SourcedRef | null | undefined) =>
    x && <span className="glodrik-muted"> · from source {x.source.name}</span>;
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
  const error =
    inventory.error ?? groups.error ?? hosts.error ?? (all && !g ? "group not found" : null);
  const edit =
    g && can(inventory.data, "edit")
      ? () => navigate(`/inventories/${inv}/groups/${g.id}/edit`)
      : undefined;
  const none = (text: string) => <span className="glodrik-muted">{text}</span>;
  const noneBadge = (
    <span className="glodrik-badge glodrik-badge-compact glodrik-badge-neutral">None</span>
  );
  const onChange = () => {
    groups.reload();
    hosts.reload();
  };
  const direct = members.filter((m) => !m.via).length;
  const failed = failedLoad(inventory, groups, {
    status: all && !g ? 404 : null,
    error: null,
    reload: groups.reload,
  });
  if (failed) return <ErrorPage {...failed} />;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {error && <Alert variant="danger" isInline title={error} className="pf-v6-u-my-sm" />}
        {g && (
          <Flex
            justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }}
            gap={{ default: "gapMd" }}
          >
            <div className="glodrik-project-title">
              <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }}>
                {/* A group is part of its inventory: the inventory's icon. */}
                <KindTitle kind="inventory">{g.name}</KindTitle>
                {newest && (
                  <LastResultBadge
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
                    names={[g.name]}
                    runCommands={runCommands}
                    variant="primary"
                  />
                )}
                {edit && (
                  <Button variant="secondary" icon={<PencilAltIcon />} onClick={edit}>
                    Edit group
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
                    {` · ${members.length} host${members.length === 1 ? "" : "s"}`}
                  </>
                ) : (
                  last.data &&
                  `No jobs yet · ${members.length} host${members.length === 1 ? "" : "s"}`
                )}
              </div>
            </div>
          </Flex>
        )}
        {g && (
          <Tabs
            activeKey={tab}
            onSelect={(_e, k) => setTab(k as TabKey)}
            aria-label="Group"
            className="glodrik-project-tabs"
          >
            <Tab eventKey="details" title={<TabTitleText>Details</TabTitleText>} />
            <Tab eventKey="hosts" title={<TabTitleText>Hosts</TabTitleText>} />
            <Tab eventKey="groups" title={<TabTitleText>Groups</TabTitleText>} />
            <Tab eventKey="variables" title={<TabTitleText>Variables</TabTitleText>} />
            <Tab eventKey="jobs" title={<TabTitleText>Jobs</TabTitleText>} />
            <Tab eventKey="stats" title={<TabTitleText>Statistics</TabTitleText>} />
          </Tabs>
        )}
        {runCommands.dialog}
      </PageSection>
      {g && all && inventory.data && entry && (
        <ChartTone tone="infra">
          <PageSection isFilled>
            {tab === "details" && (
              <div className="glodrik-project-details" key={g.id}>
                <EntryActivity e={entry} now={now} />
                {/* The form's sections as cards, in its order. */}
                <div className="glodrik-card-grid glodrik-card-grid-even">
                  <Card title="General" onEdit={edit}>
                    <Row term="Priority">{g.priority ?? none("1, Ansible's default")}</Row>
                    <Row term="From">
                      <Origin manual={g.manual} sources={g.sources} />
                    </Row>
                    <Row term="Hosts">
                      {members.length
                        ? `${members.length}${members.length > direct ? `, ${direct} directly` : ""}`
                        : none("none")}
                    </Row>
                  </Card>
                  <Card title="Connection" onEdit={edit}>
                    <Row term="Machine credential">
                      {cred.data ? (
                        <>
                          <CredentialLink c={cred.data} />
                          {fromSource(g.sourced_credential)}
                        </>
                      ) : cred.data === null ? (
                        <>
                          {none("not visible to you")}
                          {fromSource(g.sourced_credential)}
                        </>
                      ) : credId ? (
                        "…"
                      ) : (
                        noneBadge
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
                          {fromSource(g.sourced_gateway)}
                        </span>
                      ) : gw.data === null ? (
                        <>
                          {none("not visible to you")}
                          {fromSource(g.sourced_gateway)}
                        </>
                      ) : gwId ? (
                        "…"
                      ) : (
                        noneBadge
                      )}
                    </Row>
                    {(zoneId || !!zones.data?.length) && (
                      <Row term="Worker zone">
                        {zoneId ? (
                          <>
                            {zoneName(zones.data, zoneId)}
                            {fromSource(g.sourced_zone)}
                          </>
                        ) : (
                          noneBadge
                        )}
                      </Row>
                    )}
                  </Card>
                </div>
                <History
                  title="Recent changes"
                  owner="inventory_group"
                  path={`/inventories/${inv}/groups/${g.id}/history`}
                  auditLink={auditLink}
                />
              </div>
            )}
            {tab === "hosts" && (
              <GroupHostsTab
                inventory={inventory.data}
                group={g}
                groups={all}
                hosts={hosts.data ?? []}
                members={members}
                onChange={onChange}
              />
            )}
            {tab === "groups" && (
              <GroupGroupsTab
                inventory={inventory.data}
                group={g}
                groups={all}
                parents={parents}
                onChange={onChange}
              />
            )}
            {tab === "variables" && (
              <GroupVariablesTab inventory={inventory.data} group={g} parents={parents} />
            )}
            {tab === "jobs" && <EntryJobsTab e={entry} />}
            {tab === "stats" && <EntryStatsTab e={entry} />}
          </PageSection>
        </ChartTone>
      )}
    </>
  );
}

/** Its hosts: its own and its child groups' (through which). Add host in a small dialog; a row's "⋮" removes one. */
function GroupHostsTab({
  inventory,
  group,
  groups,
  hosts,
  members,
  onChange,
}: {
  inventory: Inventory;
  group: Group;
  groups: Group[];
  hosts: Host[];
  members: { name: string; via?: string }[];
  onChange: () => void;
}) {
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<string | null>(null);
  const mayEdit = can(inventory, "edit");
  const byName = new Map(hosts.map((h) => [h.name, h]));
  const childId = (name: string) => groups.find((x) => x.name === name) ?? { id: "" };
  const set = (name: string, member: boolean) =>
    setMembers(inventory, group, { hosts: withMember(group, "hosts", name, member) });
  const sourcedHost = (m: { name: string; via?: string }) =>
    !m.via && group.sourced_hosts.includes(m.name);
  // Its own first, then through child groups, until a header is clicked.
  const { sorted, th } = useSort(members, {
    host: (m) => m.name,
    member: (m) => m.via ?? "",
    from: (m) => (m.via ? "" : sourcedHost(m) ? "source" : "direct"),
  });
  const paging = usePaging(sorted);
  return (
    <>
      <MemberPanel
        add={mayEdit ? { label: "Add host", onClick: () => setAdding(true) } : undefined}
        empty={members.length ? null : "No hosts"}
        footer={paging.footer}
      >
        <Table aria-label="Hosts of this group" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("host")}>Host</Th>
              <Th sort={th("member")}>Member</Th>
              <Th sort={th("from")}>From</Th>
              {mayEdit && <Th screenReaderText="Actions" />}
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((m) => {
              const h = byName.get(m.name);
              const sourced = sourcedHost(m);
              return (
                <Tr key={m.name}>
                  <Td dataLabel="Host">
                    {h ? (
                      <KindLink
                        kind="host"
                        to={`/inventories/${inventory.id}/hosts/${h.id}`}
                        className="glodrik-name-link"
                      >
                        {m.name}
                      </KindLink>
                    ) : (
                      <span className="glodrik-mono">{m.name}</span>
                    )}
                  </Td>
                  <Td dataLabel="Member">
                    {m.via ? (
                      <>
                        through{" "}
                        <Link to={groupPage(inventory.id, childId(m.via))} className="glodrik-mono">
                          {m.via}
                        </Link>
                      </>
                    ) : (
                      "directly"
                    )}
                  </Td>
                  <Td dataLabel="From">
                    <MembershipOrigin via={m.via} sources={sourced ? group.sources : null} />
                  </Td>
                  {mayEdit && (
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowMenu
                        name={m.name}
                        items={[
                          {
                            label: "Remove from group",
                            danger: true,
                            onClick: () => setRemoving(m.name),
                            disabled: m.via
                              ? `Through its child group ${m.via}: remove it there`
                              : sourced
                                ? "A source put it there: change it in git"
                                : false,
                          },
                        ]}
                      />
                    </Td>
                  )}
                </Tr>
              );
            })}
          </Tbody>
        </Table>
      </MemberPanel>
      {adding && (
        <AddMemberDialog
          title="Add host"
          about={{ kind: "inventory", label: "Group", name: group.name }}
          field="Host"
          options={hosts
            .filter((h) => !group.hosts.includes(h.name))
            .map((h) => ({ value: h.name, label: h.name }))}
          onAdd={(name) => set(name, true)}
          onClose={() => setAdding(false)}
          onDone={() => {
            setAdding(false);
            onChange();
          }}
        />
      )}
      {removing && (
        <ConfirmModal
          title="Remove from group?"
          confirm="Remove from group"
          onClose={() => setRemoving(null)}
          action={() => set(removing, false)}
          onDone={() => {
            setRemoving(null);
            onChange();
          }}
        >
          <DialogObject kind="host" label="Host" name={removing} detail={`leaves ${group.name}`} />
        </ConfirmModal>
      )}
    </>
  );
}

/** The groups it's in (its parents, also through them, in Ansible's order: Join group, Leave group) and its child
 * groups (Add child group, Remove child group); a group can't be its own ancestor. */
function GroupGroupsTab({
  inventory,
  group,
  groups,
  parents,
  onChange,
}: {
  inventory: Inventory;
  group: Group;
  groups: Group[];
  parents: HostGroup[];
  onChange: () => void;
}) {
  const [dialog, setDialog] = useState<"join" | "child" | null>(null);
  const [leaving, setLeaving] = useState<Group | null>(null);
  const [dropping, setDropping] = useState<string | null>(null);
  const mayEdit = can(inventory, "edit");
  const byName = new Map(groups.map((x) => [x.name, x]));
  const below = descendants(group, groups);
  const above = new Set(parents.map((p) => p.group.name));
  const join = (parent: Group, member: boolean) =>
    setMembers(inventory, parent, { children: withMember(parent, "children", group.name, member) });
  const child = (name: string, member: boolean) =>
    setMembers(inventory, group, { children: withMember(group, "children", name, member) });
  const sourcedParent = (p: HostGroup) => !p.via && p.group.sourced_children.includes(group.name);
  // Parents in Ansible's order, children by name, until a header is clicked.
  const parentSort = useSort(parents, {
    group: (p) => p.group.name,
    priority: (p) => p.group.priority,
    member: (p) => p.via ?? "",
    from: (p) => (p.via ? "" : sourcedParent(p) ? "source" : "direct"),
  });
  const parentPaging = usePaging(parentSort.sorted);
  const children = group.children.map((name) => ({
    name,
    hosts: byName.get(name)?.hosts.length ?? 0,
    sourced: group.sourced_children.includes(name),
  }));
  const childSort = useSort(children, {
    group: (c) => c.name,
    hosts: (c) => c.hosts,
    from: (c) => (c.sourced ? "source" : "direct"),
  });
  const childPaging = usePaging(childSort.sorted);
  const link = (name: string) => (
    <KindLink
      kind="inventory"
      to={groupPage(inventory.id, byName.get(name) ?? { id: "" })}
      className="glodrik-name-link"
    >
      {name}
    </KindLink>
  );
  return (
    <div className="glodrik-project-details">
      <section aria-label="Parent groups">
        <Title headingLevel="h2" size="md" className="pf-v6-u-mb-sm">
          Parent groups
        </Title>
        <MemberPanel
          add={mayEdit ? { label: "Join group", onClick: () => setDialog("join") } : undefined}
          empty={parents.length ? null : "In no group"}
          footer={parentPaging.footer}
        >
          <Table aria-label="Parent groups" variant="compact">
            <Thead>
              <Tr>
                <Th sort={parentSort.th("group")}>Group</Th>
                <Th sort={parentSort.th("priority")} className="glodrik-number">
                  Priority
                </Th>
                <Th sort={parentSort.th("member")}>Member</Th>
                <Th sort={parentSort.th("from")}>From</Th>
                {mayEdit && <Th screenReaderText="Actions" />}
              </Tr>
            </Thead>
            <Tbody>
              {parentPaging.shown.map((p) => {
                const sourced = sourcedParent(p);
                return (
                  <Tr key={p.group.id}>
                    <Td dataLabel="Group">{link(p.group.name)}</Td>
                    <Td dataLabel="Priority" className="glodrik-number">
                      {p.group.priority ?? <span className="glodrik-muted">–</span>}
                    </Td>
                    <Td dataLabel="Member">
                      {p.via ? (
                        <>
                          through <span className="glodrik-mono">{p.via}</span>
                        </>
                      ) : (
                        "directly"
                      )}
                    </Td>
                    <Td dataLabel="From">
                      <MembershipOrigin via={p.via} sources={sourced ? p.group.sources : null} />
                    </Td>
                    {mayEdit && (
                      <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                        <RowMenu
                          name={p.group.name}
                          items={[
                            {
                              label: "Leave group",
                              danger: true,
                              onClick: () => setLeaving(p.group),
                              disabled: p.via
                                ? `Through its parent ${p.via}: leave that one`
                                : sourced
                                  ? "A source put it there: change it in git"
                                  : false,
                            },
                          ]}
                        />
                      </Td>
                    )}
                  </Tr>
                );
              })}
            </Tbody>
          </Table>
        </MemberPanel>
      </section>
      <section aria-label="Child groups">
        <Title headingLevel="h2" size="md" className="pf-v6-u-mb-sm">
          Child groups
        </Title>
        <MemberPanel
          add={
            mayEdit ? { label: "Add child group", onClick: () => setDialog("child") } : undefined
          }
          empty={group.children.length ? null : "No child groups"}
          footer={childPaging.footer}
        >
          <Table aria-label="Child groups" variant="compact">
            <Thead>
              <Tr>
                <Th sort={childSort.th("group")}>Group</Th>
                <Th sort={childSort.th("hosts")} className="glodrik-number">
                  Hosts
                </Th>
                <Th sort={childSort.th("from")}>From</Th>
                {mayEdit && <Th screenReaderText="Actions" />}
              </Tr>
            </Thead>
            <Tbody>
              {childPaging.shown.map(({ name, hosts: count, sourced }) => {
                return (
                  <Tr key={name}>
                    <Td dataLabel="Group">{link(name)}</Td>
                    <Td dataLabel="Hosts" className="glodrik-number">
                      {count}
                    </Td>
                    <Td dataLabel="From">
                      <MembershipOrigin sources={sourced ? group.sources : null} />
                    </Td>
                    {mayEdit && (
                      <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                        <RowMenu
                          name={name}
                          items={[
                            {
                              label: "Remove child group",
                              danger: true,
                              onClick: () => setDropping(name),
                              disabled: sourced ? "A source put it there: change it in git" : false,
                            },
                          ]}
                        />
                      </Td>
                    )}
                  </Tr>
                );
              })}
            </Tbody>
          </Table>
        </MemberPanel>
      </section>
      {dialog === "join" && (
        <AddMemberDialog
          title="Join group"
          about={{ kind: "inventory", label: "Group", name: group.name }}
          field="Group"
          options={groups
            .filter(
              (x) => x.id !== group.id && !below.has(x.name) && !x.children.includes(group.name),
            )
            .map((x) => ({ value: x.id, label: x.name }))}
          onAdd={(pid) => join(groups.find((x) => x.id === pid)!, true)}
          onClose={() => setDialog(null)}
          onDone={() => {
            setDialog(null);
            onChange();
          }}
        />
      )}
      {dialog === "child" && (
        <AddMemberDialog
          title="Add child group"
          about={{ kind: "inventory", label: "Group", name: group.name }}
          field="Group"
          options={groups
            .filter(
              (x) => x.id !== group.id && !above.has(x.name) && !group.children.includes(x.name),
            )
            .map((x) => ({ value: x.name, label: x.name }))}
          onAdd={(name) => child(name, true)}
          onClose={() => setDialog(null)}
          onDone={() => {
            setDialog(null);
            onChange();
          }}
        />
      )}
      {leaving && (
        <ConfirmModal
          title="Leave group?"
          confirm="Leave group"
          onClose={() => setLeaving(null)}
          action={() => join(leaving, false)}
          onDone={() => {
            setLeaving(null);
            onChange();
          }}
        >
          <DialogObject
            kind="inventory"
            label="Group"
            name={leaving.name}
            detail={`${group.name} leaves it`}
          />
        </ConfirmModal>
      )}
      {dropping && (
        <ConfirmModal
          title="Remove child group?"
          confirm="Remove child group"
          onClose={() => setDropping(null)}
          action={() => child(dropping, false)}
          onDone={() => {
            setDropping(null);
            onChange();
          }}
        >
          <DialogObject
            kind="inventory"
            label="Group"
            name={dropping}
            detail={`leaves ${group.name}`}
          />
        </ConfirmModal>
      )}
    </div>
  );
}

/** As a host's Variables tab: what its hosts get from it and above (group_vars/all, its parents in Ansible's order,
 * its own), then those layers; a host's other groups and its own variables can still change them. */
function GroupVariablesTab({
  inventory,
  group,
  parents,
}: {
  inventory: Inventory;
  group: Group;
  parents: HostGroup[];
}) {
  const all = inventory.vars_in_effect ?? inventory.vars;
  const withVars = parents.filter((p) => Object.keys(p.group.vars).length > 0);
  const effective = Object.assign(
    {},
    all,
    ...withVars.map((p) => p.group.vars),
    group.vars,
  ) as Record<string, unknown>;
  const own = group.sources.length
    ? `From ${group.sources.map((x) => x.name).join(", ")}${group.manual ? " and direct" : ""}`
    : "Direct";
  return (
    <div className="glodrik-card-grid">
      <VarsBlock
        title="For its hosts"
        subtitle="group_vars/all, its parent groups, then its own"
        vars={effective}
      />
      <div className="glodrik-card-column">
        <VarsBlock
          title="group_vars/all"
          subtitle={<Link to={`/inventories/${inventory.id}?tab=variables`}>Inventory</Link>}
          vars={all}
        />
        {withVars.map((p) => (
          <VarsBlock
            key={p.group.id}
            title={`group_vars/${p.group.name}`}
            vars={p.group.vars}
            subtitle={
              <Link to={groupPage(inventory.id, p.group)}>
                {[
                  "Group",
                  ...(p.group.priority !== null ? [`priority ${p.group.priority}`] : []),
                  ...(p.via ? [`via ${p.via}`] : []),
                ].join(" · ")}
              </Link>
            }
          />
        ))}
        <VarsBlock title={`group_vars/${group.name}`} subtitle={own} vars={group.vars} />
      </div>
    </div>
  );
}
