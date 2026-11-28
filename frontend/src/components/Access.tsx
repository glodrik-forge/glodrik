import { useState } from "react";
import {
  Alert, Button, Flex, FormSelect, FormSelectOption, Label, Modal, ModalBody, ModalHeader, Title,
  ToggleGroup, ToggleGroupItem, TextInput,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import UserIcon from "@patternfly/react-icons/dist/esm/icons/user-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import { api, ROLES, type Grant, type Role, type ScopeType, type UserGroup } from "../api";
import { useOwners } from "../owners";
import { useLoad } from "./useLoad";

export const ROLE_LABELS: Record<Role, string> = {
  viewer: "Viewer", use: "Use", operator: "Operator", tester: "Tester", editor: "Editor", admin: "Admin",
};
export const ROLE_HELP: Record<Role, string> = {
  viewer: "sees it, its jobs and their output",
  use: "Viewer, and attaches it to templates, hosts or groups",
  operator: "Viewer, and launches templates",
  tester: "Use, and runs working copies with the glodrik CLI (test runs) in the team",
  editor: "Use and Operator, and creates, changes, moves and deletes",
  admin: "Editor, and manages who has access",
};
const SCOPE_LABELS: Record<ScopeType, string> = {
  organization: "organization", team: "team", folder: "folder", template: "template", credential: "credential",
  gateway: "gateway", inventory: "inventory", project: "project", execution_environment: "execution environment",
};

export interface Scope {
  type: ScopeType;
  id: string;
  name: string;
  organizationId: string;
  /** The user has admin here: may add, change and remove roles. */
  canAdmin: boolean;
  /** Its owner's team (null: the organization's): a team's credential, gateway, inventory, project or execution
   * environment can be shared with other teams of the organization. */
  ownerTeam?: string | null;
}

const SHAREABLE: ScopeType[] = ["credential", "gateway", "inventory", "project", "execution_environment"];
/** Can the scope be shared with another team? Only a team's credential, gateway, inventory, project or environment. */
export const shareable = (scope: Scope) => SHAREABLE.includes(scope.type) && !!scope.ownerTeam;
/** A grant's principal for people: the team, group or user. */
export const principalName = (g: Grant) => g.grantee_team_name ?? g.group_name ?? g.user_display_name ?? g.username ?? "?";

/**
 * Who has which role on a scope, including the roles inherited from above (organization, team,
 * folders), and, for admins, adding, changing and removing the scope's own roles.
 */
export function AccessPanel({ scope, scopeNames = {} }: { scope: Scope; scopeNames?: Record<string, string> }) {
  const grants = useLoad((s) => api.get<Grant[]>(
    `/grants?scope_type=${scope.type}&scope_id=${scope.id}&inherited=true`, s), [scope.type, scope.id]);
  const groups = useLoad((s) => (scope.canAdmin
    ? api.get<UserGroup[]>(`/groups?organization=${scope.organizationId}`, s) : Promise.resolve([])),
  [scope.organizationId, scope.canAdmin]);
  const [error, setError] = useState<string | null>(null);
  const [kind, setKind] = useState<"group" | "user" | "team">("group");
  const [groupId, setGroupId] = useState("");
  const [teamId, setTeamId] = useState("");
  const owners = useOwners();
  const canShare = scope.canAdmin && shareable(scope);
  const sharedWith = new Set((grants.data ?? []).map((g) => g.grantee_team_id).filter(Boolean));
  const teams = owners.teams.filter((t) => t.organization_id === scope.organizationId && t.id !== scope.ownerTeam
    && !sharedWith.has(t.id));
  const [username, setUsername] = useState("");
  const [role, setRole] = useState<Role>("viewer");
  const [busy, setBusy] = useState(false);

  async function act(action: () => Promise<unknown>) {
    setError(null);
    setBusy(true);
    try {
      await action();
      grants.reload();
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return false;
    } finally {
      setBusy(false);
    }
  }
  async function add(e: React.FormEvent) {
    e.preventDefault();
    const principal = kind === "group" ? { group_id: groupId } : kind === "team" ? { grantee_team_id: teamId }
      : { username: username.trim() };
    // A team gets use, nothing else: sharing lets its objects refer to this one.
    const grantRole = kind === "team" ? "use" : role;
    if (await act(() => api.post("/grants", { ...principal, role: grantRole, scope_type: scope.type, scope_id: scope.id }))) {
      setUsername("");
      setTeamId("");
    }
  }

  const from = (g: Grant) => {
    if (!g.inherited) return <Label isCompact color="blue">here</Label>;
    const name = scopeNames[g.scope_id];
    return `${SCOPE_LABELS[g.scope_type]}${name ? ` ${name}` : ""}`;
  };
  const rows = grants.data ?? [];
  return (
    <>
      {(grants.error || error) && <Alert variant="danger" isInline isPlain title={grants.error ?? error} />}
      <Table aria-label={`Access to ${scope.name}`} variant="compact">
        <Thead><Tr><Th>Who</Th><Th>Role</Th><Th>From</Th>{scope.canAdmin && <Th screenReaderText="Remove" />}</Tr></Thead>
        <Tbody>
          {rows.map((g) => (
            <Tr key={g.id}>
              <Td dataLabel="Who">
                <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }}>
                  {g.group_id || g.grantee_team_id ? <UsersIcon /> : <UserIcon />}
                  <span>{g.grantee_team_id ? `Team ${g.grantee_team_name}` : g.group_name ?? g.username}</span>
                </Flex>
              </Td>
              <Td dataLabel="Role">
                {scope.canAdmin && !g.inherited && !g.grantee_team_id ? (
                  <FormSelect aria-label={`Role of ${g.group_name ?? g.username}`} value={g.role} isDisabled={busy}
                    onChange={(_e, v) => void act(() => api.patch(`/grants/${g.id}`, { role: v }))}>
                    {ROLES.map((r) => <FormSelectOption key={r} value={r} label={ROLE_LABELS[r]} />)}
                  </FormSelect>
                ) : ROLE_LABELS[g.role]}
              </Td>
              <Td dataLabel="From">{from(g)}</Td>
              {scope.canAdmin && (
                <Td isActionCell>
                  {!g.inherited && (
                    <Button variant="link" isDanger isInline isDisabled={busy}
                      aria-label={`Remove ${principalName(g)}`}
                      onClick={() => void act(() => api.delete(`/grants/${g.id}`))}>Remove</Button>
                  )}
                </Td>
              )}
            </Tr>
          ))}
          {grants.data && !rows.length && (
            <Tr><Td colSpan={4} className="glodrik-muted">Nobody has a role here yet, apart from system admins.</Td></Tr>
          )}
        </Tbody>
      </Table>
      {scope.canAdmin && (
        <form onSubmit={add} className="glodrik-access-add" aria-label="Add a role">
          <Title headingLevel="h3" size="md">Add a role</Title>
          <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsFlexEnd" }} flexWrap={{ default: "wrap" }}>
            <ToggleGroup aria-label="Group, user or team">
              <ToggleGroupItem text="Group" isSelected={kind === "group"} onChange={() => setKind("group")} />
              <ToggleGroupItem text="User" isSelected={kind === "user"} onChange={() => setKind("user")} />
              {canShare && <ToggleGroupItem text="Team" isSelected={kind === "team"} onChange={() => setKind("team")} />}
            </ToggleGroup>
            {kind === "team" ? (
              <FormSelect aria-label="Team" value={teamId} onChange={(_e, v) => setTeamId(v)} style={{ width: "16rem" }}>
                <FormSelectOption value="" label="Select a team" isPlaceholder />
                {teams.map((t) => <FormSelectOption key={t.id} value={t.id} label={owners.teamLabel(t.id)} />)}
              </FormSelect>
            ) : kind === "group" ? (
              <FormSelect aria-label="Group" value={groupId} onChange={(_e, v) => setGroupId(v)} style={{ width: "16rem" }}>
                <FormSelectOption value="" label="Select a group" isPlaceholder />
                {(groups.data ?? []).map((g) => <FormSelectOption key={g.id} value={g.id} label={g.name} />)}
              </FormSelect>
            ) : (
              <TextInput aria-label="Username" placeholder="Username" value={username} style={{ width: "16rem" }}
                onChange={(_e, v) => setUsername(v)} autoCapitalize="none" spellCheck={false} />
            )}
            {kind === "team" ? <span className="glodrik-role">Use</span> : (
              <FormSelect aria-label="Role" value={role} onChange={(_e, v) => setRole(v as Role)} style={{ width: "22rem" }}>
                {ROLES.map((r) => <FormSelectOption key={r} value={r} label={`${ROLE_LABELS[r]}: ${ROLE_HELP[r]}`} />)}
              </FormSelect>
            )}
            <Button type="submit" isDisabled={busy || (kind === "group" ? !groupId : kind === "team" ? !teamId : !username.trim())}>
              {kind === "team" ? "Share" : "Add"}</Button>
          </Flex>
        </form>
      )}
    </>
  );
}

export function AccessModal({ scope, scopeNames, onClose }: {
  scope: Scope; scopeNames?: Record<string, string>; onClose: () => void;
}) {
  return (
    <Modal isOpen onClose={onClose} variant="large" aria-labelledby="access-title">
      <ModalHeader title={`Access to ${scope.name}`} labelId="access-title"
        description="Roles given here apply to everything inside it, too. Roles from above can only be changed there." />
      <ModalBody><AccessPanel scope={scope} scopeNames={scopeNames} /></ModalBody>
    </Modal>
  );
}
