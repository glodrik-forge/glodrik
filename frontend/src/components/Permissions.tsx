import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import {
  Alert, Button, Dropdown, DropdownItem, DropdownList, Flex, Form, FormGroup, FormSelect, FormSelectOption,
  MenuToggle, Modal, ModalBody, ModalFooter, ModalHeader, Pagination, Radio, SearchInput, Select, SelectList,
  SelectOption, TextInput, Title, ToggleGroup, ToggleGroupItem, Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import EllipsisHIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-h-icon";
import LockIcon from "@patternfly/react-icons/dist/esm/icons/lock-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import ShieldIcon from "@patternfly/react-icons/dist/esm/icons/shield-alt-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import { api, type Grant, type Role, type ScopeType, type UserGroup } from "../api";
import { ROLE_LABELS, type Scope } from "./Access";
import { useLoad } from "./useLoad";
import "./permissions.css";

/** The roles that mean something on an object type, from least to most, with what each allows there. */
export const TYPE_ROLES: Partial<Record<ScopeType, { role: Role; help: string }[]>> = {
  project: [
    { role: "viewer", help: "Sees the project, its settings, the content of its syncs, its syncs and jobs." },
    { role: "use", help: "Viewer, and syncs it and uses it in job templates." },
    { role: "editor", help: "Use, and changes its settings and deletes it." },
    { role: "admin", help: "Editor, and manages who has access and its webhook secrets." },
  ],
};

const SCOPE_LABELS: Record<ScopeType, string> = {
  organization: "Organization", team: "Team", folder: "Folder", template: "Template", credential: "Credential",
  gateway: "Gateway", inventory: "Inventory", project: "Project",
};
const PER_PAGE = 10;

const who = (g: Grant) => g.group_name ?? g.user_display_name ?? g.username ?? "?";
const initials = (name: string) => name.split(/[\s._-]+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("");

function RoleTag({ role }: { role: Role }) {
  return <span className="sindri-role">{ROLE_LABELS[role]}</span>;
}

function Principal({ g }: { g: Grant }) {
  const sub = g.group_id
    ? `Group · ${g.group_member_count ?? 0} member${g.group_member_count === 1 ? "" : "s"}`
    : `User · ${g.username}`;
  return (
    <Flex gap={{ default: "gapMd" }} alignItems={{ default: "alignItemsCenter" }} flexWrap={{ default: "nowrap" }}>
      {g.group_id
        ? <span className="sindri-principal-icon" aria-hidden><UsersIcon /></span>
        : <span className="sindri-avatar" aria-hidden>{initials(who(g))}</span>}
      <div>
        <div className="sindri-strong">{who(g)}</div>
        <div className="sindri-muted sindri-small">{sub}</div>
      </div>
    </Flex>
  );
}

/** A single choice filter in the toolbar: "Type: All". */
export function ChoiceFilter({ label, value, options, onChange }: {
  label: string; value: string; options: { value: string; label: string }[]; onChange: (v: string) => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Select isOpen={open} onOpenChange={setOpen} selected={value}
      onSelect={(_e, v) => { onChange(String(v)); setOpen(false); }}
      toggle={(ref) => (
        <MenuToggle ref={ref} onClick={() => setOpen((o) => !o)} isExpanded={open} style={{ minWidth: "10rem" }}>
          {label}: {options.find((o) => o.value === value)?.label}
        </MenuToggle>
      )}>
      <SelectList>{options.map((o) => <SelectOption key={o.value} value={o.value}>{o.label}</SelectOption>)}</SelectList>
    </Select>
  );
}

/** Grant access, or change the role of a direct grant. */
function GrantModal({ scope, roles, grant, onClose, onDone }: {
  scope: Scope; roles: { role: Role; help: string }[]; grant?: Grant; onClose: () => void; onDone: () => void;
}) {
  const groups = useLoad((s) => (grant ? Promise.resolve([])
    : api.get<UserGroup[]>(`/groups?organization=${scope.organizationId}`, s)), [scope.organizationId, grant]);
  const [kind, setKind] = useState<"group" | "user">("group");
  const [groupId, setGroupId] = useState("");
  const [username, setUsername] = useState("");
  const [role, setRole] = useState<Role>(grant?.role ?? roles[0]!.role);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const ready = grant ? role !== grant.role : kind === "group" ? !!groupId : !!username.trim();
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (grant) {
        await api.patch(`/grants/${grant.id}`, { role });
      } else {
        const principal = kind === "group" ? { group_id: groupId } : { username: username.trim() };
        await api.post("/grants", { ...principal, role, scope_type: scope.type, scope_id: scope.id });
      }
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }
  // A role outside the type's list (e.g. operator given before) stays choosable while it's the grant's.
  const choices = grant && !roles.some((r) => r.role === grant.role)
    ? [{ role: grant.role, help: "As given; on this type it adds nothing to the role below it." }, ...roles] : roles;
  return (
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="grant-title">
      <ModalHeader labelId="grant-title" title={grant ? `Role of ${who(grant)}` : `Grant access to ${scope.name}`} />
      <ModalBody>
        {error && <Alert variant="danger" isInline isPlain title={error} className="pf-v6-u-mb-md" />}
        <Form id="grant-form" onSubmit={(e) => void submit(e)}>
          {!grant && (
            <>
              <FormGroup label="Who" fieldId="grant-who" role="group">
                <ToggleGroup aria-label="Group or user">
                  <ToggleGroupItem text="Group" isSelected={kind === "group"} onChange={() => setKind("group")} />
                  <ToggleGroupItem text="User" isSelected={kind === "user"} onChange={() => setKind("user")} />
                </ToggleGroup>
              </FormGroup>
              {kind === "group" ? (
                <FormGroup label="Group" fieldId="grant-group">
                  <FormSelect id="grant-group" value={groupId} onChange={(_e, v) => setGroupId(v)}>
                    <FormSelectOption value="" label="Select a group" isPlaceholder />
                    {(groups.data ?? []).map((g) => <FormSelectOption key={g.id} value={g.id} label={g.name} />)}
                  </FormSelect>
                </FormGroup>
              ) : (
                <FormGroup label="Username" fieldId="grant-user">
                  <TextInput id="grant-user" value={username} onChange={(_e, v) => setUsername(v)}
                    autoCapitalize="none" spellCheck={false} />
                </FormGroup>
              )}
            </>
          )}
          <FormGroup label="Role" fieldId="grant-role" role="radiogroup">
            {choices.map((r) => (
              <Radio key={r.role} id={`grant-role-${r.role}`} name="grant-role" label={ROLE_LABELS[r.role]}
                description={r.help} isChecked={role === r.role} onChange={() => setRole(r.role)} />
            ))}
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="grant-form" isLoading={busy} isDisabled={busy || !ready}>
          {grant ? "Save" : "Grant access"}
        </Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

function RowMenu({ g, onRemove }: { g: Grant; onRemove: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <Dropdown isOpen={open} onOpenChange={setOpen} popperProps={{ position: "end" }}
      toggle={(ref) => (
        <MenuToggle ref={ref} variant="plain" aria-label={`More for ${who(g)}`} isExpanded={open}
          onClick={() => setOpen((o) => !o)}><EllipsisHIcon /></MenuToggle>
      )}>
      <DropdownList>
        <DropdownItem isDanger onClick={() => { setOpen(false); onRemove(); }}>Remove access</DropdownItem>
      </DropdownList>
    </Dropdown>
  );
}

/**
 * Who has access to an object: its own grants and those inherited from above (organization, team,
 * folders), filterable; admins grant, change and remove the object's own. Beside it, the roles that mean
 * something on the object's type. children: further sections below the table (e.g. webhook secrets).
 */
export function PermissionsView({ scope, organizationName, children }: {
  scope: Scope; organizationName?: string; children?: React.ReactNode;
}) {
  const grants = useLoad((s) => api.get<Grant[]>(
    `/grants?scope_type=${scope.type}&scope_id=${scope.id}&inherited=true`, s), [scope.type, scope.id]);
  const roles = TYPE_ROLES[scope.type] ?? (["viewer", "use", "operator", "editor", "admin"] as Role[])
    .map((role) => ({ role, help: "" }));
  const [search, setSearch] = useState("");
  const [type, setType] = useState("all");
  const [role, setRole] = useState("all");
  const [page, setPage] = useState(1);
  const [dialog, setDialog] = useState<{ grant?: Grant } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setPage(1), [search, type, role]);
  const label = SCOPE_LABELS[scope.type];

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (grants.data ?? [])
      .filter((g) => (!q || [g.group_name, g.username, g.user_display_name].some((x) => x?.toLowerCase().includes(q)))
        && (type === "all" || (type === "group") === !!g.group_id)
        && (role === "all" || g.role === role))
      // Direct first, then inherited from the nearest; by name within.
      .sort((a, b) => Number(a.inherited) - Number(b.inherited) || who(a).localeCompare(who(b)));
  }, [grants.data, search, type, role]);
  const shown = rows.slice((page - 1) * PER_PAGE, page * PER_PAGE);
  const total = grants.data?.length ?? 0;

  async function remove(g: Grant) {
    if (!window.confirm(`Remove the role of ${who(g)} on ${scope.name}?`)) return;
    setError(null);
    try {
      await api.delete(`/grants/${g.id}`);
      grants.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  const source = (g: Grant) => {
    if (!g.inherited) return "Direct";
    const name = g.scope_name ? ` · ${g.scope_name}` : "";
    const text = <>{SCOPE_LABELS[g.scope_type]}{name}</>;
    return (
      <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }} flexWrap={{ default: "nowrap" }}>
        <LockIcon className="sindri-muted" />
        {g.scope_type === "organization" ? <Link to="/organization">{text}</Link> : <span>{text}</span>}
      </Flex>
    );
  };

  return (
    <div className="sindri-permissions">
      <div className="sindri-permissions-main">
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}>
          <div>
            <Title headingLevel="h2" size="xl">{label} access</Title>
            <p className="sindri-muted">Who can see, use and manage this {label.toLowerCase()}.</p>
          </div>
          {scope.canAdmin && <Button icon={<PlusIcon />} onClick={() => setDialog({})}>Grant access</Button>}
        </Flex>
        <div className="sindri-panel sindri-permissions-banner">
          <ShieldIcon />
          <span>Organization admins have access through {organizationName ?? "the organization"}, and system admins everywhere.</span>
          <Link to="/organization">View organization</Link>
        </div>
        {(grants.error || error) && <Alert variant="danger" isInline isPlain title={grants.error ?? error} />}
        <div className="sindri-panel">
          <Flex className="sindri-permissions-toolbar" gap={{ default: "gapMd" }} alignItems={{ default: "alignItemsCenter" }}>
            <SearchInput aria-label="Find a user or group" placeholder="Find a user or group…" value={search}
              onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} style={{ flex: 1, minWidth: "14rem" }} />
            <ChoiceFilter label="Type" value={type} onChange={setType}
              options={[{ value: "all", label: "All" }, { value: "user", label: "Users" }, { value: "group", label: "Groups" }]} />
            <ChoiceFilter label="Role" value={role} onChange={setRole}
              options={[{ value: "all", label: "All" }, ...(["viewer", "use", "operator", "editor", "admin"] as Role[])
                .filter((r) => roles.some((x) => x.role === r) || grants.data?.some((g) => g.role === r))
                .map((r) => ({ value: r, label: ROLE_LABELS[r] }))]} />
          </Flex>
          <Table aria-label={`Access to ${scope.name}`} variant="compact" className="sindri-permissions-table">
            <Thead><Tr><Th width={40}>Principal</Th><Th>Role</Th><Th>Access source</Th><Th modifier="fitContent" className="sindri-row-action">Actions</Th></Tr></Thead>
            <Tbody>
              {shown.map((g) => (
                <Tr key={g.id}>
                  <Td dataLabel="Principal"><Principal g={g} /></Td>
                  <Td dataLabel="Role"><RoleTag role={g.role} /></Td>
                  <Td dataLabel="Access source">{source(g)}</Td>
                  <Td dataLabel="Actions" className="sindri-row-action">
                    {g.inherited ? (
                      <Tooltip content={`Changed on the ${SCOPE_LABELS[g.scope_type].toLowerCase()}`}>
                        <span className="sindri-muted" tabIndex={0}>Inherited</span>
                      </Tooltip>
                    ) : scope.canAdmin ? (
                      <Flex gap={{ default: "gapXs" }} flexWrap={{ default: "nowrap" }}>
                        <Tooltip content="Change the role">
                          <Button variant="plain" aria-label={`Change the role of ${who(g)}`} icon={<PencilAltIcon />}
                            onClick={() => setDialog({ grant: g })} />
                        </Tooltip>
                        <RowMenu g={g} onRemove={() => void remove(g)} />
                      </Flex>
                    ) : <span className="sindri-muted">–</span>}
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
          {grants.data && !rows.length && (
            <p className="sindri-muted sindri-empty-row">
              {total ? "Nobody matches." : "Nobody has a role here yet, apart from organization and system admins."}
            </p>
          )}
          <Flex className="sindri-table-foot" justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsCenter" }}>
            <span className="sindri-muted sindri-small">{rows.length} assignment{rows.length === 1 ? "" : "s"}</span>
            <Pagination itemCount={rows.length} perPage={PER_PAGE} page={page} isCompact perPageOptions={[]}
              onSetPage={(_e, n) => setPage(n)} />
          </Flex>
        </div>
        {children}
      </div>
      <aside className="sindri-panel sindri-roles-card" aria-label={`${label} roles`}>
        <Title headingLevel="h2" size="lg">{label} roles</Title>
        <ol className="sindri-role-ladder">
          {roles.map((r) => (
            <li key={r.role}>
              <RoleTag role={r.role} />
              <span>{r.help}</span>
            </li>
          ))}
        </ol>
        <p className="sindri-muted sindri-small">
          Roles add up and are inherited downwards: a role on the organization or team applies here, too, and
          is changed there.
        </p>
      </aside>
      {dialog && (
        <GrantModal scope={scope} roles={roles} grant={dialog.grant} onClose={() => setDialog(null)}
          onDone={() => { setDialog(null); grants.reload(); }} />
      )}
    </div>
  );
}
