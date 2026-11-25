import { useContext, useState } from "react";
import { useNavigate } from "react-router";
import {
  Alert, Button, Content, EmptyState, EmptyStateBody, Flex, Form, FormGroup, FormHelperText, HelperText, HelperTextItem, Label, LabelGroup, Modal, ModalBody, ModalFooter,
  ModalHeader, PageSection, Tab, Tabs, TabTitleText, TextArea, TextInput, Title, Toolbar, ToolbarContent, ToolbarItem,
} from "@patternfly/react-core";
import { ActionsColumn, Table, Tbody, Td, Th, Thead, Tr, type IAction } from "@patternfly/react-table";
import { api, can, type Member, type Organization, type Team, type UserGroup } from "../api";
import { TableFooter, usePaging } from "../components/TableFooter";
import { AccessModal, AccessPanel } from "../components/Access";
import { ReportTokens } from "../components/ReportTokens";
import { DefaultCredentials } from "../components/DefaultCredentials";
import { GalaxyServers } from "../components/GalaxyServers";
import { useLoad } from "../components/useLoad";
import { MeContext } from "../me";
import { useOrg } from "../org";
import { NotificationsTable } from "../components/NotificationsCard";
import { useOwners } from "../owners";

function useSubmit(onClose: () => void, onDone: () => void) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      onDone();
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  return { error, busy, submit };
}

/** A group's directory groups as typed: one per line (or comma-separated), without blanks or repeats. */
export function directoryGroups(text: string): string[] {
  return [...new Set(text.split(/[\n,]/).map((x) => x.trim()).filter(Boolean))];
}

type Named = { name: string; description: string; directory_groups?: string[] };

/** Name and description: organizations, teams and groups all have them; groups also directory groups. */
function NamedModal({ title, initial, directory, onSave, onClose, onDone }: {
  title: string; initial?: Named; directory?: boolean;
  onSave: (v: Named) => Promise<unknown>; onClose: () => void; onDone: () => void;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [dirs, setDirs] = useState((initial?.directory_groups ?? []).join("\n"));
  const value = (): Named => ({ name: name.trim(), description, ...(directory ? { directory_groups: directoryGroups(dirs) } : {}) });
  const { error, busy, submit } = useSubmit(onClose, onDone);
  return (
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="named-title">
      <ModalHeader title={title} labelId="named-title" />
      <ModalBody>
        <Form id="named-form" onSubmit={(e) => { e.preventDefault(); void submit(() => onSave(value())); }}>
          {error && <Alert variant="danger" isInline isPlain title={error} />}
          <FormGroup label="Name" isRequired fieldId="named-name">
            <TextInput id="named-name" value={name} onChange={(_e, v) => setName(v)} isRequired autoFocus maxLength={127} />
          </FormGroup>
          <FormGroup label="Description" fieldId="named-description">
            <TextArea id="named-description" value={description} onChange={(_e, v) => setDescription(v)} rows={2} />
          </FormGroup>
          {directory && (
            <FormGroup label="Directory groups" fieldId="named-directory">
              <TextArea id="named-directory" value={dirs} onChange={(_e, v) => setDirs(v)} rows={3}
                className="glodrik-mono" placeholder="linux-ops" autoCapitalize="none" spellCheck={false} />
              <FormHelperText><HelperText><HelperTextItem>
                One per line: the single sign-on provider's groups (as in its groups claim, e.g. Keycloak's
                "linux-ops" or "/it/linux-ops") whose members are in this group. Updated at every sign-in;
                members added here by hand stay.
              </HelperTextItem></HelperText></FormHelperText>
            </FormGroup>
          )}
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="named-form" isLoading={busy} isDisabled={busy || !name.trim()}>{initial ? "Save" : "Create"}</Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

function ConfirmDelete({ what, note, path, onClose, onDone }: {
  what: string; note: string; path: string; onClose: () => void; onDone: () => void;
}) {
  const { error, busy, submit } = useSubmit(onClose, onDone);
  return (
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="confirm-title">
      <ModalHeader title={`Delete ${what}?`} labelId="confirm-title" titleIconVariant="warning" />
      <ModalBody>
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        {note}
      </ModalBody>
      <ModalFooter>
        <Button variant="danger" isLoading={busy} isDisabled={busy} onClick={() => submit(() => api.delete(path))}>Delete</Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

function MembersModal({ group, canAdmin, onClose }: { group: UserGroup; canAdmin: boolean; onClose: () => void }) {
  const members = useLoad((s) => api.get<Member[]>(`/groups/${group.id}/members`, s), [group.id]);
  const memberPaging = usePaging(members.data ?? []);
  const [username, setUsername] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function act(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
      members.reload();
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return false;
    }
  }
  return (
    <Modal isOpen onClose={onClose} variant="medium" aria-labelledby="members-title">
      <ModalHeader title={`Members of ${group.name}`} labelId="members-title"
        description="Members get the roles the group has. Changes apply at once." />
      <ModalBody>
        {(members.error || error) && <Alert variant="danger" isInline isPlain title={members.error ?? error} />}
        <div className="glodrik-panel">
          <Table aria-label="Members" variant="compact">
            <Thead><Tr><Th>Username</Th><Th>Name</Th><Th>Source</Th>{canAdmin && <Th screenReaderText="Remove" />}</Tr></Thead>
            <Tbody>
              {memberPaging.shown.map((m) => (
                <Tr key={m.user_id}>
                  <Td dataLabel="Username">{m.username}</Td>
                  <Td dataLabel="Name">{m.name}</Td>
                  <Td dataLabel="Source">
                    {m.source === "oidc" ? <Label isCompact color="teal">Directory</Label> : "Added here"}
                  </Td>
                  {canAdmin && (
                    <Td isActionCell>
                      <Button variant="link" isDanger isInline aria-label={`Remove ${m.username}`}
                        onClick={() => void act(() => api.delete(`/groups/${group.id}/members/${m.user_id}`))}>Remove</Button>
                    </Td>
                  )}
                </Tr>
              ))}
              {members.data && !members.data.length && <Tr><Td colSpan={4} className="glodrik-muted">No members yet.</Td></Tr>}
            </Tbody>
          </Table>
        </div>
        {!!members.data?.length && <TableFooter {...memberPaging.footer} noun={["member", "members"]} />}
        {canAdmin && (
          <form className="glodrik-access-add" aria-label="Add a member" onSubmit={async (e) => {
            e.preventDefault();
            if (await act(() => api.post(`/groups/${group.id}/members`, { username: username.trim() }))) setUsername("");
          }}>
            <Flex gap={{ default: "gapSm" }}>
              <TextInput aria-label="Username to add" placeholder="Username" value={username} style={{ width: "16rem" }}
                onChange={(_e, v) => setUsername(v)} autoCapitalize="none" spellCheck={false} />
              <Button type="submit" isDisabled={!username.trim()}>Add member</Button>
            </Flex>
          </form>
        )}
      </ModalBody>
    </Modal>
  );
}

type Dialog =
  | { kind: "editOrg" } | { kind: "deleteOrg" }
  | { kind: "newTeam" } | { kind: "editTeam" | "deleteTeam" | "teamAccess"; team: Team }
  | { kind: "newGroup" } | { kind: "editGroup" | "deleteGroup" | "members"; group: UserGroup };

/**
 * The current organization: its teams, groups and the roles on the whole organization. Organization
 * admins manage teams and groups; team admins edit their team and its roles.
 */
export function OrganizationPage() {
  const { current: org, reload: reloadOrgs } = useOrg();
  const me = useContext(MeContext);
  const navigate = useNavigate();
  const owners = useOwners();
  const [tab, setTab] = useState<string | number>("teams");
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const teams = useLoad((s) => (org ? api.get<Team[]>(`/teams?organization=${org.id}`, s) : Promise.resolve([])), [org?.id]);
  const groups = useLoad((s) => (org ? api.get<UserGroup[]>(`/groups?organization=${org.id}`, s) : Promise.resolve([])), [org?.id]);
  const teamPaging = usePaging(teams.data ?? []);
  const groupPaging = usePaging(groups.data ?? []);
  if (!org) {
    return (
      <PageSection isFilled>
        <EmptyState titleText="No organization" headingLevel="h1">
          <EmptyStateBody>You aren't a member of any organization yet.</EmptyStateBody>
        </EmptyState>
      </PageSection>
    );
  }
  const orgAdmin = can(org, "admin");
  const close = () => setDialog(null);
  const names = { [org.id]: org.name, ...Object.fromEntries((teams.data ?? []).map((t) => [t.id, t.name])) };

  const teamActions = (t: Team): IAction[] => [
    { title: "Access", onClick: () => setDialog({ kind: "teamAccess", team: t }) },
    ...(can(t, "admin") ? [{ title: "Edit", onClick: () => setDialog({ kind: "editTeam", team: t }) }] : []),
    ...(orgAdmin ? [{ isSeparator: true }, { title: "Delete", isDanger: true, onClick: () => setDialog({ kind: "deleteTeam", team: t }) }] : []),
  ];
  const groupActions = (g: UserGroup): IAction[] => [
    { title: "Members", onClick: () => setDialog({ kind: "members", group: g }) },
    ...(orgAdmin ? [
      { title: "Edit", onClick: () => setDialog({ kind: "editGroup", group: g }) },
      { isSeparator: true },
      { title: "Delete", isDanger: true, onClick: () => setDialog({ kind: "deleteGroup", group: g }) },
    ] : []),
  ];

  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }}>
          <Title headingLevel="h1">{org.name}</Title>
          <Flex gap={{ default: "gapSm" }}>
            {orgAdmin && <Button variant="secondary" onClick={() => setDialog({ kind: "editOrg" })}>Edit</Button>}
            {me?.is_admin && <Button variant="link" isDanger onClick={() => setDialog({ kind: "deleteOrg" })}>Delete</Button>}
          </Flex>
        </Flex>
        <Content component="p" className="glodrik-muted">
          {org.description || "Organizations are isolated from each other: nothing is shared or referenced across them."}
        </Content>
      </PageSection>
      <PageSection isFilled>
        <Tabs activeKey={tab} onSelect={(_e, k) => setTab(k)} aria-label="Organization">
          <Tab eventKey="teams" title={<TabTitleText>Teams</TabTitleText>}>
            {teams.error && <Alert variant="danger" isInline title={teams.error} />}
            {orgAdmin && (
              <Toolbar><ToolbarContent><ToolbarItem>
                <Button onClick={() => setDialog({ kind: "newTeam" })}>New team</Button>
              </ToolbarItem></ToolbarContent></Toolbar>
            )}
            <div className="glodrik-panel">
              <Table aria-label="Teams" variant="compact">
                <Thead><Tr><Th>Team</Th><Th>Description</Th><Th>Your role</Th><Th screenReaderText="Actions" /></Tr></Thead>
                <Tbody>
                  {teamPaging.shown.map((t) => (
                    <Tr key={t.id}>
                      <Td dataLabel="Team">
                        <Button variant="link" isInline onClick={() => navigate(`/templates?team=${t.id}`)}>{t.name}</Button>
                      </Td>
                      <Td dataLabel="Description">{t.description}</Td>
                      <Td dataLabel="Your role">{roleLabel(t.access)}</Td>
                      <Td isActionCell><ActionsColumn items={teamActions(t)} /></Td>
                    </Tr>
                  ))}
                </Tbody>
              </Table>
            </div>
            {teams.data && <TableFooter {...teamPaging.footer} noun={["team", "teams"]} />}
          </Tab>
          <Tab eventKey="groups" title={<TabTitleText>Groups</TabTitleText>}>
            {groups.error && <Alert variant="danger" isInline title={groups.error} />}
            <Content component="p" className="glodrik-muted">
              Groups are sets of users. Give a group a role on the organization, a team, a folder or a single
              object through its Access; members get that role.
            </Content>
            {orgAdmin && (
              <Toolbar><ToolbarContent><ToolbarItem>
                <Button onClick={() => setDialog({ kind: "newGroup" })}>New group</Button>
              </ToolbarItem></ToolbarContent></Toolbar>
            )}
            <div className="glodrik-panel">
              <Table aria-label="Groups" variant="compact">
                <Thead><Tr><Th>Group</Th><Th>Description</Th><Th>Directory groups</Th><Th screenReaderText="Actions" /></Tr></Thead>
                <Tbody>
                  {groupPaging.shown.map((g) => (
                    <Tr key={g.id}>
                      <Td dataLabel="Group">{g.name}</Td>
                      <Td dataLabel="Description">{g.description}</Td>
                      <Td dataLabel="Directory groups">
                        <LabelGroup numLabels={3}>
                          {g.directory_groups.map((d) => <Label key={d} isCompact color="teal">{d}</Label>)}
                        </LabelGroup>
                      </Td>
                      <Td isActionCell><ActionsColumn items={groupActions(g)} /></Td>
                    </Tr>
                  ))}
                </Tbody>
              </Table>
            </div>
            {groups.data && <TableFooter {...groupPaging.footer} noun={["group", "groups"]} />}
          </Tab>
          <Tab eventKey="credentials" title={<TabTitleText>Default credentials</TabTitleText>}>
            <DefaultCredentials org={org} teams={teams.data ?? []} owners={owners}
              onChange={() => { reloadOrgs(); teams.reload(); }} />
          </Tab>
          <Tab eventKey="galaxy" title={<TabTitleText>Galaxy servers</TabTitleText>}>
            <GalaxyServers org={org} onChange={reloadOrgs} />
          </Tab>
          <Tab eventKey="notifications" title={<TabTitleText>Notifications</TabTitleText>}>
            <Content component="p" className="glodrik-muted">
              Notifiers attached here hear about every job and sync of the organization; attach them closer (a template,
              folder, project or inventory) for less.
            </Content>
            <NotificationsTable scope={{ type: "organization", id: org.id }} organizationId={org.id} canEdit={can(org, "edit")} note={false} />
          </Tab>
          {(orgAdmin || (teams.data ?? []).some((t) => can(t, "admin"))) && (
            <Tab eventKey="external" title={<TabTitleText>External runs</TabTitleText>}>
              <ReportTokens org={org} teams={teams.data ?? []} />
            </Tab>
          )}
          <Tab eventKey="access" title={<TabTitleText>Access</TabTitleText>}>
            <Content component="p" className="glodrik-muted">
              Roles on the organization apply to all its teams and everything in them.
            </Content>
            <AccessPanel scope={{ type: "organization", id: org.id, name: org.name, organizationId: org.id, canAdmin: orgAdmin }}
              scopeNames={names} />
          </Tab>
        </Tabs>
      </PageSection>

      {dialog?.kind === "editOrg" && (
        <NamedModal title={`Edit ${org.name}`} initial={org} onClose={close} onDone={reloadOrgs}
          onSave={(v) => api.patch<Organization>(`/organizations/${org.id}`, v)} />
      )}
      {dialog?.kind === "deleteOrg" && (
        <ConfirmDelete what={`organization ${org.name}`} path={`/organizations/${org.id}`} onClose={close} onDone={reloadOrgs}
          note="Only empty organizations can be deleted: without teams, groups and objects of their own. Their jobs are deleted too." />
      )}
      {dialog?.kind === "newTeam" && (
        <NamedModal title="New team" onClose={close} onDone={teams.reload}
          onSave={(v) => api.post("/teams", { ...v, organization_id: org.id })} />
      )}
      {dialog?.kind === "editTeam" && (
        <NamedModal title={`Edit ${dialog.team.name}`} initial={dialog.team} onClose={close} onDone={teams.reload}
          onSave={(v) => api.patch(`/teams/${dialog.team.id}`, v)} />
      )}
      {dialog?.kind === "deleteTeam" && (
        <ConfirmDelete what={`team ${dialog.team.name}`} path={`/teams/${dialog.team.id}`} onClose={close} onDone={teams.reload}
          note="Only empty teams can be deleted: without folders, templates and objects. Their jobs stay with the organization." />
      )}
      {dialog?.kind === "teamAccess" && (
        <AccessModal onClose={close} scopeNames={names}
          scope={{ type: "team", id: dialog.team.id, name: dialog.team.name, organizationId: org.id, canAdmin: can(dialog.team, "admin") }} />
      )}
      {dialog?.kind === "newGroup" && (
        <NamedModal title="New group" directory onClose={close} onDone={groups.reload}
          onSave={(v) => api.post("/groups", { ...v, organization_id: org.id })} />
      )}
      {dialog?.kind === "editGroup" && (
        <NamedModal title={`Edit ${dialog.group.name}`} initial={dialog.group} directory onClose={close} onDone={groups.reload}
          onSave={(v) => api.patch(`/groups/${dialog.group.id}`, v)} />
      )}
      {dialog?.kind === "deleteGroup" && (
        <ConfirmDelete what={`group ${dialog.group.name}`} path={`/groups/${dialog.group.id}`} onClose={close} onDone={groups.reload}
          note="Its members lose the roles the group has." />
      )}
      {dialog?.kind === "members" && <MembersModal group={dialog.group} canAdmin={orgAdmin} onClose={close} />}
    </>
  );
}

/** The highest role the capabilities amount to, for display. */
export function roleLabel(access: string[]): React.ReactNode {
  const has = (c: string) => access.includes(c);
  const role = has("admin") ? "Admin" : has("edit") ? "Editor" : has("test") ? "Tester" : has("run") ? "Operator" : has("use") ? "Use"
    : has("view") ? "Viewer" : null;
  return role ? <Label isCompact>{role}</Label> : <span className="glodrik-muted">only inside</span>;
}

/** System admins: a new organization. */
export function NewOrganizationModal({ onClose, onDone }: { onClose: () => void; onDone: (o: Organization) => void }) {
  return (
    <NamedModal title="New organization" onClose={onClose} onDone={() => undefined}
      onSave={async (v) => onDone(await api.post<Organization>("/organizations", v))} />
  );
}
