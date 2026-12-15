// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A group's page (docs: design/users-and-permissions.md): its single sign-on groups and recent changes, its members
// (organization admins add and remove them), and the roles it has, which its members get.

import {
  Alert,
  Button,
  Dropdown,
  DropdownItem,
  DropdownList,
  EmptyState,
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
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { api, can, type Grant, type Member, type UserGroup } from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { ROLE_LABELS } from "../components/Access";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { Card, KindLink, Row } from "../components/DetailCard";
import { History, useAuditLink } from "../components/History";
import { KindTitle } from "../components/KindTitle";
import { SCOPE_LABELS } from "../components/Permissions";
import { RowActions } from "../components/RowActions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useLoad } from "../components/useLoad";
import { type IconKind, KIND_ICONS } from "../kindIcons";
import { useOrg } from "../org";
import { grantLink } from "../organization";
import { DeleteGroupModal } from "./Organization";
import { AddMemberModal } from "./OrganizationMembers";
import "./project-detail.css";
import { ErrorPage } from "../components/ErrorPage";
import { useSort } from "../components/useSort";
import { failedLoad } from "../errorPages";

const TABS = ["details", "members", "roles"] as const;
type TabKey = (typeof TABS)[number];
const none = (text = "–") => <span className="glodrik-muted">{text}</span>;
const initials = (m: Member) =>
  (m.name || m.username)
    .split(/\s+/)
    .map((w) => w[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

export function UserGroupPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { current: org } = useOrg();
  const [params, setParams] = useSearchParams();
  const tab: TabKey = TABS.find((t) => t === params.get("tab")) ?? "details";
  const group = useLoad((s) => api.get<UserGroup>(`/groups/${id}`, s), [id]);
  const members = useLoad((s) => api.get<Member[]>(`/groups/${id}/members`, s), [id]);
  const roles = useLoad((s) => api.get<Grant[]>(`/groups/${id}/grants`, s), [id]);
  const g = group.data;
  useBreadcrumb([{ label: g?.name ?? "…" }]);
  const auditLink = useAuditLink(g ? { ...g, organization_id: g.organization_id } : null);
  const [menu, setMenu] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const admin = can(org ?? undefined, "admin");
  const tabTitle = (label: string) => <TabTitleText>{label}</TabTitleText>;

  const failed = failedLoad(group);
  if (failed) return <ErrorPage {...failed} />;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {group.error && <Alert variant="danger" isInline title={group.error} />}
        {g && (
          <Flex
            justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }}
            gap={{ default: "gapMd" }}
          >
            <div className="glodrik-project-title">
              <KindTitle kind="group">{g.name}</KindTitle>
              {g.description && <p className="glodrik-project-description">{g.description}</p>}
            </div>
            {admin && (
              <Flex gap={{ default: "gapSm" }}>
                <Button icon={<PencilAltIcon />} onClick={() => navigate(`/groups/${g.id}/edit`)}>
                  Edit group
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
                      isDanger
                      onClick={() => {
                        setMenu(false);
                        setDeleting(true);
                      }}
                    >
                      Delete group
                    </DropdownItem>
                  </DropdownList>
                </Dropdown>
              </Flex>
            )}
          </Flex>
        )}
        {g && (
          <Tabs
            activeKey={tab}
            onSelect={(_e, k) =>
              setParams(k === "details" ? {} : { tab: String(k) }, { replace: true })
            }
            aria-label="Group"
          >
            <Tab eventKey="details" title={tabTitle("Details")} />
            <Tab eventKey="members" title={tabTitle("Members")} />
            <Tab eventKey="roles" title={tabTitle("Roles")} />
          </Tabs>
        )}
      </PageSection>
      <PageSection isFilled>
        {g && tab === "details" && (
          <div className="glodrik-project-details">
            <div className="glodrik-card-grid glodrik-card-grid-even">
              <Card
                title="Single sign-on"
                onEdit={admin ? () => navigate(`/groups/${g.id}/edit`) : undefined}
              >
                <Row term="Directory groups">
                  {g.directory_groups.length ? (
                    <span className="glodrik-tags">
                      {g.directory_groups.map((d) => (
                        <span key={d} className="glodrik-tag glodrik-mono">
                          {d}
                        </span>
                      ))}
                    </span>
                  ) : (
                    none("None: its members are added here")
                  )}
                </Row>
              </Card>
              <Card title="Members and roles">
                <Row term="Members">
                  {members.data ? <Link to="?tab=members">{members.data.length}</Link> : "…"}
                </Row>
                <Row term="Roles">
                  {roles.data ? <Link to="?tab=roles">{roles.data.length}</Link> : "…"}
                </Row>
              </Card>
            </div>
            <History
              title="Recent changes"
              owner="user_group"
              path={`/groups/${g.id}/history`}
              auditLink={auditLink}
            />
          </div>
        )}
        {g && tab === "members" && (
          <Members
            group={g}
            members={members.data}
            error={members.error}
            canAdmin={admin}
            onChange={members.reload}
          />
        )}
        {g && tab === "roles" && <Roles roles={roles.data} error={roles.error} />}
      </PageSection>
      {deleting && g && (
        <DeleteGroupModal
          group={g}
          onClose={() => setDeleting(false)}
          onDone={() => navigate("/organization?tab=groups")}
        />
      )}
    </>
  );
}

/** The group's members, with where each comes from; organization admins add (by username) and remove them. */
function Members({
  group,
  members,
  error,
  canAdmin,
  onChange,
}: {
  group: UserGroup;
  members?: Member[];
  error: string | null;
  canAdmin: boolean;
  onChange: () => void;
}) {
  const [search, setSearch] = useState("");
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<Member | null>(null);
  const q = search.trim().toLowerCase();
  const shown = useMemo(
    () => (members ?? []).filter((m) => !q || `${m.username} ${m.name}`.toLowerCase().includes(q)),
    [members, q],
  );
  const { sorted, th } = useSort(
    shown,
    {
      name: (m) => m.name || m.username,
      source: (m) => (m.source === "oidc" ? "Directory" : "Added here"),
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, q);

  return (
    <>
      {error && <Alert variant="danger" isInline isPlain title={error} className="pf-v6-u-mb-md" />}
      <div className="glodrik-panel">
        <Toolbar>
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput
                aria-label="Find a member"
                placeholder="Find a member…"
                value={search}
                onChange={(_e, v) => setSearch(v)}
                onClear={() => setSearch("")}
                style={{ minWidth: "18rem" }}
              />
            </ToolbarItem>
            {canAdmin && (
              <ToolbarItem align={{ default: "alignEnd" }}>
                <Button variant="secondary" icon={<PlusIcon />} onClick={() => setAdding(true)}>
                  Add member
                </Button>
              </ToolbarItem>
            )}
          </ToolbarContent>
        </Toolbar>
        <Table aria-label="Members" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("name")}>Member</Th>
              <Th sort={th("source")}>Source</Th>
              <Th screenReaderText="Actions" />
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((m) => (
              <Tr key={m.user_id}>
                <Td dataLabel="Member">
                  <Flex
                    gap={{ default: "gapMd" }}
                    alignItems={{ default: "alignItemsCenter" }}
                    flexWrap={{ default: "nowrap" }}
                  >
                    <span className="glodrik-avatar" aria-hidden>
                      {initials(m)}
                    </span>
                    <div>
                      <div className="glodrik-strong">{m.name || m.username}</div>
                      {m.name && m.name !== m.username && (
                        <div className="glodrik-muted">{m.username}</div>
                      )}
                    </div>
                  </Flex>
                </Td>
                <Td dataLabel="Source">
                  <span className="glodrik-tag">
                    {m.source === "oidc" ? "Directory" : "Added here"}
                  </span>
                </Td>
                <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                  {canAdmin && (
                    <RowActions
                      name={m.username}
                      more={[
                        {
                          label: "Remove from the group",
                          danger: true,
                          onClick: () => setRemoving(m),
                        },
                      ]}
                    />
                  )}
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
        {members && !shown.length && (
          <EmptyState
            titleText={members.length ? "No member matches" : "No members yet"}
            headingLevel="h2"
            variant="sm"
          />
        )}
      </div>
      {!!members?.length && <TableFooter {...paging.footer} />}
      {adding && (
        <AddMemberModal groups={[group]} onClose={() => setAdding(false)} onDone={onChange} />
      )}
      {removing && (
        <ConfirmModal
          title="Remove member?"
          confirm="Remove member"
          icon={<TrashIcon />}
          action={() => api.delete(`/groups/${group.id}/members/${removing.user_id}`)}
          onClose={() => setRemoving(null)}
          onDone={() => {
            setRemoving(null);
            onChange();
          }}
        >
          <DialogObject
            label="Member"
            icon={
              <span className="glodrik-avatar" aria-hidden>
                {initials(removing)}
              </span>
            }
            name={removing.name || removing.username}
            detail={removing.username}
          />
          <p>
            {removing.source === "oidc"
              ? "They lose the group's roles until their next sign-in puts them back."
              : "They lose the roles the group has."}
          </p>
        </ConfirmModal>
      )}
    </>
  );
}

/** The roles the group has, where (as far as the user sees), each opening its place. */
function Roles({ roles, error }: { roles?: Grant[]; error: string | null }) {
  const { sorted, th } = useSort(roles ?? [], {
    where: (r) => r.scope_name ?? r.scope_id,
    kind: (r) => SCOPE_LABELS[r.scope_type as keyof typeof SCOPE_LABELS] ?? r.scope_type,
    role: (r) => ROLE_LABELS[r.role],
  });
  const paging = usePaging(sorted);
  return (
    <>
      {error && <Alert variant="danger" isInline isPlain title={error} className="pf-v6-u-mb-md" />}
      <div className="glodrik-panel">
        <Table aria-label="Roles" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("where")}>Where</Th>
              <Th sort={th("kind")}>Kind</Th>
              <Th sort={th("role")}>Role</Th>
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((r) => {
              const to = grantLink(r.scope_type, r.scope_id);
              const name = r.scope_name ?? r.scope_id;
              return (
                <Tr key={r.id}>
                  <Td dataLabel="Where">
                    {to && r.scope_type in KIND_ICONS ? (
                      <KindLink kind={r.scope_type as IconKind} to={to}>
                        {name}
                      </KindLink>
                    ) : to ? (
                      <Link to={to}>{name}</Link>
                    ) : (
                      name
                    )}
                  </Td>
                  <Td dataLabel="Kind">
                    {SCOPE_LABELS[r.scope_type as keyof typeof SCOPE_LABELS] ?? r.scope_type}
                  </Td>
                  <Td dataLabel="Role">
                    <span className="glodrik-role">{ROLE_LABELS[r.role]}</span>
                  </Td>
                </Tr>
              );
            })}
          </Tbody>
        </Table>
        {roles && !roles.length && (
          <EmptyState titleText="No roles yet" headingLevel="h2" variant="sm" />
        )}
      </div>
      {!!roles?.length && <TableFooter {...paging.footer} />}
    </>
  );
}
