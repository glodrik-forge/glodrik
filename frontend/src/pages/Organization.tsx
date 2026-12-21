// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The current organization's page (docs: design/users-and-permissions.md), laid out as an object's: what it holds,
// its defaults and recent changes; its teams and groups (each with a page of its own: Team.tsx, Group.tsx), its
// defaults, Galaxy servers, notifications, external runs and permissions. Tabs are in the URL.

import {
  Alert,
  Button,
  Dropdown,
  DropdownItem,
  DropdownList,
  EmptyState,
  EmptyStateBody,
  EmptyStateFooter,
  Flex,
  MenuToggle,
  PageSection,
  SearchInput,
  Tab,
  Tabs,
  TabTitleText,
  Toolbar,
  ToolbarContent,
  ToolbarItem,
} from "@patternfly/react-core";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useContext, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import {
  api,
  type Credential,
  can,
  type ExecutionEnvironment,
  type Organization,
  type PlaceSummary,
  type Team,
  type UserGroup,
} from "../api";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { CountTiles } from "../components/CountTiles";
import { CredentialLink } from "../components/CredentialIcon";
import { Defaults } from "../components/Defaults";
import { Card, Row } from "../components/DetailCard";
import { DefaultEnvironment } from "../components/EnvironmentSelect";
import { GalaxyServers, LIBRARY_SERVER, LibraryServerLink } from "../components/GalaxyServers";
import { History, useAuditLink } from "../components/History";
import { KindTitle } from "../components/KindTitle";
import { NotificationsTab } from "../components/NotificationsCard";
import { PermissionsView } from "../components/Permissions";
import { ReportTokens } from "../components/ReportTokens";
import { RowActions } from "../components/RowActions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useLoad } from "../components/useLoad";
import { VaultCredentialList } from "../components/VaultCredentialsPick";
import { KIND_ICONS, KIND_TONES, toneClass, tonedIcon } from "../kindIcons";
import { MeContext } from "../me";
import { useOrg } from "../org";
import { countTiles, roleOf } from "../organization";
import { type Owners, useOwners } from "../owners";
import { MembersTab } from "./OrganizationMembers";
import "./project-detail.css";
import { useSort } from "../components/useSort";

const TABS = [
  "details",
  "teams",
  "members",
  "groups",
  "credentials",
  "galaxy",
  "notifications",
  "external",
  "permissions",
] as const;
type TabKey = (typeof TABS)[number];
const none = (text = "–") => <span className="glodrik-muted">{text}</span>;
const TeamIcon = KIND_ICONS.team;
const GroupIcon = KIND_ICONS.group;
const adminTone = toneClass(KIND_TONES.organization);

export function OrganizationPage() {
  const { current: org, reload: reloadOrgs } = useOrg();
  const me = useContext(MeContext);
  const navigate = useNavigate();
  const owners = useOwners();
  const [params, setParams] = useSearchParams();
  const tab: TabKey = TABS.find((t) => t === params.get("tab")) ?? "details";
  const setTab = (k: TabKey) => setParams(k === "details" ? {} : { tab: k }, { replace: true });
  const teams = useLoad(
    (s) => (org ? api.get<Team[]>(`/teams?organization=${org.id}`, s) : Promise.resolve([])),
    [org?.id],
  );
  const groups = useLoad(
    (s) => (org ? api.get<UserGroup[]>(`/groups?organization=${org.id}`, s) : Promise.resolve([])),
    [org?.id],
  );
  const summary = useLoad(
    (s) =>
      org ? api.get<PlaceSummary>(`/organizations/${org.id}/summary`, s) : Promise.resolve(null),
    [org?.id],
  );
  const [menu, setMenu] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const auditLink = useAuditLink(org ? { ...org, organization_id: org.id } : null);
  if (!org) {
    return (
      <PageSection isFilled>
        <EmptyState titleText="No organization" headingLevel="h1" icon={tonedIcon("organization")}>
          {me?.is_admin ? (
            <EmptyStateFooter>
              <Button icon={<PlusIcon />} onClick={() => navigate("/organization/new")}>
                New organization
              </Button>
            </EmptyStateFooter>
          ) : (
            <EmptyStateBody>You aren't a member of any organization yet.</EmptyStateBody>
          )}
        </EmptyState>
      </PageSection>
    );
  }
  const orgAdmin = can(org, "admin");
  const teamAdmin = orgAdmin || (teams.data ?? []).some((t) => can(t, "admin"));
  const shown = TABS.filter((t) => t !== "external" || teamAdmin);
  const titles: Record<TabKey, string> = {
    details: "Details",
    teams: "Teams",
    members: "Members",
    groups: "Groups",
    credentials: "Defaults",
    galaxy: "Galaxy servers",
    notifications: "Notifications",
    external: "External runs",
    permissions: "Permissions",
  };

  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        <Flex
          justifyContent={{ default: "justifyContentSpaceBetween" }}
          alignItems={{ default: "alignItemsFlexStart" }}
          flexWrap={{ default: "wrap" }}
          gap={{ default: "gapMd" }}
        >
          <div className="glodrik-project-title">
            <KindTitle kind="organization">{org.name}</KindTitle>
            {org.description && <p className="glodrik-project-description">{org.description}</p>}
          </div>
          {(orgAdmin || me?.is_admin) && (
            <Flex gap={{ default: "gapSm" }}>
              {me?.is_admin && (
                <Button
                  variant="secondary"
                  icon={<PlusIcon />}
                  onClick={() => navigate("/organization/new")}
                >
                  New organization
                </Button>
              )}
              {orgAdmin && (
                <Button icon={<PencilAltIcon />} onClick={() => navigate("/organization/edit")}>
                  Edit organization
                </Button>
              )}
              {me?.is_admin && (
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
                      isDanger
                      onClick={() => {
                        setMenu(false);
                        setDeleting(true);
                      }}
                    >
                      Delete organization
                    </DropdownItem>
                  </DropdownList>
                </Dropdown>
              )}
            </Flex>
          )}
        </Flex>
        <Tabs activeKey={tab} onSelect={(_e, k) => setTab(k as TabKey)} aria-label="Organization">
          {shown.map((t) => (
            <Tab key={t} eventKey={t} title={<TabTitleText>{titles[t]}</TabTitleText>} />
          ))}
        </Tabs>
      </PageSection>
      <PageSection isFilled>
        {tab === "details" && (
          <div className="glodrik-project-details">
            {summary.error && <Alert variant="danger" isInline title={summary.error} />}
            {summary.data && (
              <CountTiles
                label="What it holds"
                tiles={countTiles(summary.data)}
                onOpen={(t) =>
                  t.to.startsWith("?") ? setTab(t.to.slice(5) as TabKey) : navigate(t.to)
                }
              />
            )}
            <OrganizationDefaults
              org={org}
              owners={owners}
              onEdit={orgAdmin ? setTab : undefined}
            />
            <History
              title="Recent changes"
              owner="organization"
              path={`/organizations/${org.id}/history`}
              auditLink={auditLink}
            />
          </div>
        )}
        {tab === "teams" && (
          <TeamsTab
            org={org}
            teams={teams.data}
            error={teams.error}
            onChange={() => {
              teams.reload();
              summary.reload();
            }}
          />
        )}
        {tab === "members" && <MembersTab org={org} groups={groups.data ?? []} />}
        {tab === "groups" && (
          <GroupsTab
            org={org}
            groups={groups.data}
            error={groups.error}
            onChange={() => {
              groups.reload();
              summary.reload();
            }}
          />
        )}
        {tab === "credentials" && (
          <Defaults
            org={org}
            teams={teams.data ?? []}
            owners={owners}
            onChange={() => {
              reloadOrgs();
              teams.reload();
            }}
          />
        )}
        {tab === "galaxy" && <GalaxyServers org={org} onChange={reloadOrgs} />}
        {tab === "notifications" && (
          <NotificationsTab
            scope={{ type: "organization", id: org.id }}
            organizationId={org.id}
            ownerTeam={null}
            canEdit={can(org, "edit")}
            history={{ path: `/organizations/${org.id}/history`, owner: "organization" }}
          />
        )}
        {tab === "external" && teamAdmin && <ReportTokens org={org} teams={teams.data ?? []} />}
        {tab === "permissions" && (
          <>
            <PermissionsView
              organizationName={org.name}
              scope={{
                type: "organization",
                id: org.id,
                name: org.name,
                organizationId: org.id,
                canAdmin: orgAdmin,
              }}
            />
            <History
              title="Recent changes"
              owner="organization"
              path={`/organizations/${org.id}/history?topic=access`}
              auditLink={auditLink}
            />
          </>
        )}
      </PageSection>
      {deleting && (
        <DeleteOrganizationModal
          org={org}
          summary={summary.data ?? undefined}
          onClose={() => setDeleting(false)}
          onDone={() => {
            reloadOrgs();
            navigate("/overview");
          }}
        />
      )}
    </>
  );
}

/** The organization's defaults, as their tabs set them: the machine and vault credentials and the execution
 * environment, and the Galaxy servers in order. */
function OrganizationDefaults({
  org,
  owners,
  onEdit,
}: {
  org: Organization;
  owners: Owners;
  onEdit?: (t: TabKey) => void;
}) {
  const creds = useLoad(
    (s) => api.get<Credential[]>(`/credentials?organization=${org.id}`, s),
    [org.id],
  );
  const ees = useLoad(
    (s) => api.get<ExecutionEnvironment[]>(`/execution-environments?organization=${org.id}`, s),
    [org.id],
  );
  const byId = new Map((creds.data ?? []).map((c) => [c.id, c]));
  const link = (id: string) =>
    byId.get(id) ? <CredentialLink c={byId.get(id)!} /> : none("One you can't see");
  return (
    <div className="glodrik-card-grid glodrik-card-grid-even">
      <Card title="Defaults" onEdit={onEdit && (() => onEdit("credentials"))}>
        <Row term="Machine credential">
          {org.default_credential_id ? link(org.default_credential_id) : none("None")}
        </Row>
        <Row term="Vault credentials">
          <VaultCredentialList own={org.default_vault_credential_ids} creds={creds.data} />
        </Row>
        <Row term="Execution environment">
          <DefaultEnvironment team={null} org={org} ees={ees.data} owners={owners} />
        </Row>
      </Card>
      <Card title="Galaxy servers" onEdit={onEdit && (() => onEdit("galaxy"))}>
        <Row term="In order">
          {org.galaxy_credential_ids.length ? (
            <span className="glodrik-card-list">
              {org.galaxy_credential_ids.map((id) => (
                <span key={id}>{id === LIBRARY_SERVER ? <LibraryServerLink /> : link(id)}</span>
              ))}
            </span>
          ) : (
            none("None: Ansible Galaxy")
          )}
        </Row>
      </Card>
    </div>
  );
}

/** The organization's teams: each opens its page; organization admins add and delete them. */
function TeamsTab({
  org,
  teams,
  error,
  onChange,
}: {
  org: Organization;
  teams?: Team[];
  error: string | null;
  onChange: () => void;
}) {
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [deleting, setDeleting] = useState<Team | null>(null);
  const q = search.trim().toLowerCase();
  const shown = useMemo(
    () => (teams ?? []).filter((t) => !q || `${t.name} ${t.description}`.toLowerCase().includes(q)),
    [teams, q],
  );
  const { sorted, th } = useSort(
    shown,
    {
      name: (t) => t.name,
      role: (t) => roleOf(t.access),
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, q);
  const orgAdmin = can(org, "admin");
  return (
    <>
      {error && <Alert variant="danger" isInline title={error} className="pf-v6-u-mb-md" />}
      <div className="glodrik-panel">
        <Toolbar>
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput
                aria-label="Find a team"
                placeholder="Find a team…"
                value={search}
                onChange={(_e, v) => setSearch(v)}
                onClear={() => setSearch("")}
                style={{ minWidth: "18rem" }}
              />
            </ToolbarItem>
            {orgAdmin && (
              <ToolbarItem align={{ default: "alignEnd" }}>
                <Button
                  variant="secondary"
                  icon={<PlusIcon />}
                  onClick={() => navigate("/teams/new")}
                >
                  New team
                </Button>
              </ToolbarItem>
            )}
          </ToolbarContent>
        </Toolbar>
        <Table aria-label="Teams" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("name")}>Team</Th>
              <Th sort={th("role")}>Your role</Th>
              <Th screenReaderText="Actions" />
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((t) => (
              <Tr key={t.id}>
                <Td dataLabel="Team">
                  <div className="glodrik-row-identity">
                    <span className="glodrik-row-icon">
                      <TeamIcon className={adminTone} aria-hidden />
                    </span>
                    <div>
                      <Link to={`/teams/${t.id}`} className="glodrik-name-link">
                        {t.name}
                      </Link>
                      {t.description && (
                        <div className="glodrik-muted glodrik-ellipsis">{t.description}</div>
                      )}
                    </div>
                  </div>
                </Td>
                <Td dataLabel="Your role">
                  {roleOf(t.access) ? (
                    <span className="glodrik-role">{roleOf(t.access)}</span>
                  ) : (
                    none("Only inside it")
                  )}
                </Td>
                <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                  <RowActions
                    name={t.name}
                    edit={can(t, "admin") && `/teams/${t.id}/edit`}
                    remove={orgAdmin && (() => setDeleting(t))}
                  />
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
        {teams && !shown.length && (
          <EmptyState
            titleText={teams.length ? "No team matches" : "No teams yet"}
            headingLevel="h2"
            variant="sm"
          />
        )}
      </div>
      {!!teams?.length && <TableFooter {...paging.footer} />}
      {deleting && (
        <DeleteTeamModal team={deleting} onClose={() => setDeleting(null)} onDone={onChange} />
      )}
    </>
  );
}

/** The organization's groups of users: each opens its page; organization admins add and delete them. */
function GroupsTab({
  org,
  groups,
  error,
  onChange,
}: {
  org: Organization;
  groups?: UserGroup[];
  error: string | null;
  onChange: () => void;
}) {
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [deleting, setDeleting] = useState<UserGroup | null>(null);
  const q = search.trim().toLowerCase();
  const shown = useMemo(
    () =>
      (groups ?? []).filter(
        (g) =>
          !q ||
          [g.name, g.description, ...g.directory_groups].some((v) => v.toLowerCase().includes(q)),
      ),
    [groups, q],
  );
  const { sorted, th } = useSort(
    shown,
    {
      name: (g) => g.name,
      members: (g) => g.member_count ?? 0,
      directory: (g) => g.directory_groups.join(", "),
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, q);
  const orgAdmin = can(org, "admin");
  return (
    <>
      {error && <Alert variant="danger" isInline title={error} className="pf-v6-u-mb-md" />}
      <div className="glodrik-panel">
        <Toolbar>
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput
                aria-label="Find a group"
                placeholder="Find a group…"
                value={search}
                onChange={(_e, v) => setSearch(v)}
                onClear={() => setSearch("")}
                style={{ minWidth: "18rem" }}
              />
            </ToolbarItem>
            {orgAdmin && (
              <ToolbarItem align={{ default: "alignEnd" }}>
                <Button
                  variant="secondary"
                  icon={<PlusIcon />}
                  onClick={() => navigate("/groups/new")}
                >
                  New group
                </Button>
              </ToolbarItem>
            )}
          </ToolbarContent>
        </Toolbar>
        <Table aria-label="Groups" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("name")}>Group</Th>
              <Th sort={th("members")} modifier="nowrap">
                Members
              </Th>
              <Th sort={th("directory")}>Directory groups</Th>
              <Th screenReaderText="Actions" />
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((g) => (
              <Tr key={g.id}>
                <Td dataLabel="Group">
                  <div className="glodrik-row-identity">
                    <span className="glodrik-row-icon">
                      <GroupIcon className={adminTone} aria-hidden />
                    </span>
                    <div>
                      <Link to={`/groups/${g.id}`} className="glodrik-name-link">
                        {g.name}
                      </Link>
                      {g.description && (
                        <div className="glodrik-muted glodrik-ellipsis">{g.description}</div>
                      )}
                    </div>
                  </div>
                </Td>
                <Td dataLabel="Members" className="glodrik-number">
                  {g.member_count ?? 0}
                </Td>
                <Td dataLabel="Directory groups">
                  {g.directory_groups.length ? (
                    <span className="glodrik-tags">
                      {g.directory_groups.map((d) => (
                        <span key={d} className="glodrik-tag glodrik-mono">
                          {d}
                        </span>
                      ))}
                    </span>
                  ) : (
                    none()
                  )}
                </Td>
                <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                  <RowActions
                    name={g.name}
                    edit={orgAdmin && `/groups/${g.id}/edit`}
                    remove={orgAdmin && (() => setDeleting(g))}
                  />
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
        {groups && !shown.length && (
          <EmptyState
            titleText={groups.length ? "No group matches" : "No groups yet"}
            headingLevel="h2"
            variant="sm"
          />
        )}
      </div>
      {!!groups?.length && <TableFooter {...paging.footer} />}
      {deleting && (
        <DeleteGroupModal group={deleting} onClose={() => setDeleting(null)} onDone={onChange} />
      )}
    </>
  );
}

/** What a place still holds, in words ("3 templates, 1 project"), for the delete dialogs. */
function holds(s: PlaceSummary, withTeams = false): string {
  const parts: [number, string][] = [
    ...(withTeams
      ? ([
          [s.teams ?? 0, "team"],
          [s.groups ?? 0, "group"],
        ] as [number, string][])
      : []),
    [s.folders, "folder"],
    [s.templates, "template"],
    [s.projects, "project"],
    [s.inventories, "inventory"],
    [s.credentials, "credential"],
    [s.environments, "execution environment"],
    [s.notifiers, "notifier"],
  ];
  return parts
    .filter(([n]) => n > 0)
    .map(
      ([n, w]) =>
        `${n} ${w === "inventory" && n !== 1 ? "inventories" : `${w}${n === 1 ? "" : "s"}`}`,
    )
    .join(", ");
}

/** Delete a team, on the dialog blueprint: only an empty one (what it holds keeps it). */
export function DeleteTeamModal({
  team,
  onClose,
  onDone,
}: {
  team: Team;
  onClose: () => void;
  onDone: () => void;
}) {
  const { reload } = useOrg();
  const summary = useLoad((s) => api.get<PlaceSummary>(`/teams/${team.id}/summary`, s), [team.id]);
  const left = summary.data ? holds(summary.data) : "";
  return (
    <ConfirmModal
      title="Delete team?"
      confirm="Delete team"
      icon={<TrashIcon />}
      disabled={!summary.data || Boolean(left)}
      action={() => api.delete(`/teams/${team.id}`)}
      onClose={onClose}
      onDone={() => {
        reload();
        onClose();
        onDone();
      }}
    >
      <DialogObject kind="team" label="Team" name={team.name} />
      <p>
        {left
          ? `It can't be deleted while it holds ${left}.`
          : "Its jobs stay with the organization."}
      </p>
    </ConfirmModal>
  );
}

/** Delete a group, on the dialog blueprint. */
export function DeleteGroupModal({
  group,
  onClose,
  onDone,
}: {
  group: UserGroup;
  onClose: () => void;
  onDone: () => void;
}) {
  return (
    <ConfirmModal
      title="Delete group?"
      confirm="Delete group"
      icon={<TrashIcon />}
      action={() => api.delete(`/groups/${group.id}`)}
      onClose={onClose}
      onDone={() => {
        onClose();
        onDone();
      }}
    >
      <DialogObject kind="group" label="Group" name={group.name} />
      <p>Its members lose the roles the group has.</p>
    </ConfirmModal>
  );
}

/** Delete the organization (system admins), on the dialog blueprint: only an empty one. */
function DeleteOrganizationModal({
  org,
  summary,
  onClose,
  onDone,
}: {
  org: Organization;
  summary?: PlaceSummary;
  onClose: () => void;
  onDone: () => void;
}) {
  const left = summary ? holds(summary, true) : "";
  return (
    <ConfirmModal
      title="Delete organization?"
      confirm="Delete organization"
      icon={<TrashIcon />}
      disabled={!summary || Boolean(left)}
      action={() => api.delete(`/organizations/${org.id}`)}
      onClose={onClose}
      onDone={() => {
        onClose();
        onDone();
      }}
    >
      <DialogObject kind="organization" label="Organization" name={org.name} />
      <p>
        {left ? `It can't be deleted while it holds ${left}.` : "Its jobs are deleted with it."}
      </p>
    </ConfirmModal>
  );
}
