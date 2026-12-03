// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The organization's Members tab (docs: design/folders-and-permissions.md, "In the UI"): who is in it, through its
// groups or a role of their own; organization admins add someone to a group and take people out. Accounts
// themselves are Administration › Users.

import {
  Alert,
  Button,
  EmptyState,
  Form,
  FormGroup,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  SearchInput,
  TextInput,
  Toolbar,
  ToolbarContent,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { api, can, type Organization, type OrgMember, type UserGroup } from "../api";
import { ROLE_LABELS } from "../components/Access";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { KindLink } from "../components/DetailCard";
import { FilterSelect } from "../components/FilterSelect";
import { MenuSelect } from "../components/FormCard";
import { formatTime } from "../components/format";
import { initials } from "../components/GrantAccess";
import { RowActions } from "../components/RowActions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useLoad } from "../components/useLoad";
import { type IconKind, KIND_ICONS, KIND_TONES, toneClass } from "../kindIcons";
import { grantLink, memberLeaves } from "../organization";
import "./organization.css";
import "./project-form.css";
import { useSort } from "../components/useSort";

const none = (text = "–") => <span className="glodrik-muted">{text}</span>;
const GroupIcon = KIND_ICONS.group;

export function MembersTab({ org, groups }: { org: Organization; groups: UserGroup[] }) {
  const members = useLoad(
    (s) => api.get<OrgMember[]>(`/organizations/${org.id}/members`, s),
    [org.id],
  );
  const [search, setSearch] = useState("");
  const [inGroups, setInGroups] = useState<string[]>([]);
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<OrgMember | null>(null);
  const admin = can(org, "admin");
  const q = search.trim().toLowerCase();
  const shown = useMemo(
    () =>
      (members.data ?? []).filter(
        (m) =>
          (!q || `${m.username} ${m.name}`.toLowerCase().includes(q)) &&
          (!inGroups.length || m.groups.some((g) => inGroups.includes(g.id))),
      ),
    [members.data, q, inGroups],
  );
  const { sorted, th } = useSort(
    shown,
    {
      name: (m) => m.name || m.username,
      groups: (m) => m.groups.map((g) => g.name).join(", "),
      roles: (m) => m.roles.length,
      last: (m) => (m.last_login_at ? -new Date(m.last_login_at).getTime() : null),
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, JSON.stringify([q, inGroups]));
  const groupOptions = groups.map((g) => ({ value: g.id, label: g.name }));

  return (
    <>
      {members.error && (
        <Alert variant="danger" isInline title={members.error} className="pf-v6-u-mb-md" />
      )}
      <div className="glodrik-panel">
        <Toolbar clearAllFilters={() => setInGroups([])}>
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
            <FilterSelect
              category="Group"
              options={groupOptions}
              chosen={inGroups}
              onChange={setInGroups}
            />
            {admin && (
              <ToolbarItem align={{ default: "alignEnd" }}>
                {groups.length ? (
                  <Button variant="secondary" icon={<PlusIcon />} onClick={() => setAdding(true)}>
                    Add member
                  </Button>
                ) : (
                  <Tooltip content="Members join through a group; create one first">
                    <Button variant="secondary" icon={<PlusIcon />} isAriaDisabled>
                      Add member
                    </Button>
                  </Tooltip>
                )}
              </ToolbarItem>
            )}
          </ToolbarContent>
        </Toolbar>
        <Table aria-label="Members" variant="compact" className="glodrik-members">
          <Thead>
            <Tr>
              <Th sort={th("name")}>Member</Th>
              <Th sort={th("groups")}>Groups</Th>
              <Th sort={th("roles")}>Own roles</Th>
              {admin && (
                <Th sort={th("last")} modifier="nowrap">
                  Last sign-in
                </Th>
              )}
              <Th screenReaderText="Actions" />
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((m) => {
              const directory = m.groups.filter((g) => g.source === "oidc").map((g) => g.name);
              return (
                <Tr key={m.user_id}>
                  <Td dataLabel="Member">
                    <div className="glodrik-row-identity">
                      <span className="glodrik-avatar" aria-hidden>
                        {initials(m.name || m.username)}
                      </span>
                      <div>
                        <div className="glodrik-strong">
                          {m.name || m.username}
                          {m.disabled && (
                            <>
                              {" "}
                              <span className="glodrik-tag">Disabled</span>
                            </>
                          )}
                        </div>
                        {m.name && m.name !== m.username && (
                          <div className="glodrik-muted">{m.username}</div>
                        )}
                      </div>
                    </div>
                  </Td>
                  <Td dataLabel="Groups">
                    {m.groups.length ? (
                      <div className="glodrik-member-list">
                        {m.groups.map((g) => (
                          <div key={g.id}>
                            <KindLink kind="group" to={`/groups/${g.id}`}>
                              {g.name}
                            </KindLink>
                            {g.source === "oidc" && (
                              <span className="glodrik-muted"> · Directory</span>
                            )}
                          </div>
                        ))}
                      </div>
                    ) : (
                      none()
                    )}
                  </Td>
                  <Td dataLabel="Own roles">
                    {m.roles.length ? (
                      <div className="glodrik-member-list">
                        {m.roles.map((r) => {
                          const to = grantLink(r.scope_type, r.scope_id);
                          const name = r.scope_name ?? r.scope_id;
                          return (
                            <div key={r.id} className="glodrik-member-role">
                              <span className="glodrik-role">{ROLE_LABELS[r.role]}</span>
                              {to && r.scope_type in KIND_ICONS ? (
                                <KindLink kind={r.scope_type as IconKind} to={to}>
                                  {name}
                                </KindLink>
                              ) : (
                                <span>{name}</span>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    ) : (
                      none()
                    )}
                  </Td>
                  {admin && (
                    <Td dataLabel="Last sign-in" modifier="nowrap">
                      {m.last_login_at ? formatTime(m.last_login_at) : none("Never")}
                    </Td>
                  )}
                  <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                    {admin && (
                      <RowActions
                        name={m.username}
                        more={[
                          {
                            label: "Remove from organization",
                            danger: true,
                            onClick: () => setRemoving(m),
                            disabled: directory.length
                              ? `A member through the directory (${directory.join(", ")})`
                              : false,
                          },
                        ]}
                      />
                    )}
                  </Td>
                </Tr>
              );
            })}
          </Tbody>
        </Table>
        {members.data && !shown.length && (
          <EmptyState
            titleText={members.data.length ? "No member matches" : "No members yet"}
            headingLevel="h2"
            variant="sm"
          />
        )}
      </div>
      {!!members.data?.length && <TableFooter {...paging.footer} />}
      {adding && (
        <AddMemberModal groups={groups} onClose={() => setAdding(false)} onDone={members.reload} />
      )}
      {removing && (
        <ConfirmModal
          title="Remove member?"
          confirm="Remove member"
          icon={<TrashIcon />}
          action={() => api.delete(`/organizations/${org.id}/members/${removing.user_id}`)}
          onClose={() => setRemoving(null)}
          onDone={() => {
            setRemoving(null);
            members.reload();
          }}
        >
          <DialogObject
            label="Member"
            icon={
              <span className="glodrik-avatar" aria-hidden>
                {initials(removing.name || removing.username)}
              </span>
            }
            name={removing.name || removing.username}
            detail={removing.username}
          />
          <p>{memberLeaves(removing)}</p>
        </ConfirmModal>
      )}
    </>
  );
}

/**
 * Adding someone by username to a group of the organization, on the dialog blueprint. From the organization the
 * group is chosen; from a group's page it's that one.
 */
export function AddMemberModal({
  groups,
  onClose,
  onDone,
}: {
  groups: UserGroup[];
  onClose: () => void;
  onDone: () => void;
}) {
  const [username, setUsername] = useState("");
  const [group, setGroup] = useState(groups.length === 1 ? groups[0]!.id : "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const ready = !!username.trim() && !!group;

  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!ready || busy) return;
    setBusy(true);
    setError(null);
    try {
      await api.post(`/groups/${group}/members`, { username: username.trim() });
      onDone();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <Modal
      variant="small"
      isOpen
      onClose={busy ? undefined : onClose}
      aria-labelledby="add-member-title"
    >
      <ModalHeader title="Add member" labelId="add-member-title" />
      <ModalBody className="glodrik-dialog-body">
        <Form id="add-member-form" onSubmit={add}>
          {error && <Alert variant="danger" isInline title={error} />}
          <FormGroup label="Username" isRequired fieldId="member-username">
            <TextInput
              id="member-username"
              value={username}
              onChange={(_e, v) => setUsername(v)}
              isRequired
              autoFocus
              autoCapitalize="none"
              spellCheck={false}
            />
          </FormGroup>
          {groups.length > 1 && (
            <FormGroup label="Group" isRequired fieldId="member-group">
              <MenuSelect
                id="member-group"
                value={group}
                onChange={setGroup}
                filter={groups.length > 10}
                options={groups.map((g) => ({
                  value: g.id,
                  label: g.name,
                  icon: <GroupIcon className={toneClass(KIND_TONES.group)} aria-hidden />,
                }))}
              />
            </FormGroup>
          )}
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          form="add-member-form"
          icon={<PlusIcon />}
          isLoading={busy}
          isDisabled={busy || !ready}
        >
          Add member
        </Button>
      </ModalFooter>
    </Modal>
  );
}
