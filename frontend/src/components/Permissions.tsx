import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import {
  Alert, Button, Dropdown, DropdownItem, DropdownList, Flex, Form, FormGroup, MenuToggle, Modal, ModalBody,
  ModalFooter, ModalHeader, Radio, SearchInput, Select, SelectList, SelectOption, Title, Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import EllipsisHIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-h-icon";
import LockIcon from "@patternfly/react-icons/dist/esm/icons/lock-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import ShieldIcon from "@patternfly/react-icons/dist/esm/icons/shield-alt-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import { api, type Grant, type Role, type ScopeType } from "../api";
import { TableFooter, usePaging } from "./TableFooter";
import { ROLE_LABELS, type Scope } from "./Access";
import { GrantAccessView, initials, RolesCard } from "./GrantAccess";
import { useLoad } from "./useLoad";
import { ConfirmModal } from "./ConfirmModal";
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
  gateway: "Gateway", inventory: "Inventory", project: "Project", execution_environment: "Execution environment",
};

const who = (g: Grant) => g.group_name ?? g.user_display_name ?? g.username ?? "?";

function RoleTag({ role }: { role: Role }) {
  return <span className="glodrik-role">{ROLE_LABELS[role]}</span>;
}

function Principal({ g }: { g: Grant }) {
  const sub = g.group_id
    ? `Group · ${g.group_member_count ?? 0} member${g.group_member_count === 1 ? "" : "s"}`
    : `User · ${g.username}`;
  return (
    <Flex gap={{ default: "gapMd" }} alignItems={{ default: "alignItemsCenter" }} flexWrap={{ default: "nowrap" }}>
      {g.group_id
        ? <span className="glodrik-principal-icon" aria-hidden><UsersIcon /></span>
        : <span className="glodrik-avatar" aria-hidden>{initials(who(g))}</span>}
      <div>
        <div className="glodrik-strong">{who(g)}</div>
        <div className="glodrik-muted glodrik-small">{sub}</div>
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

/** Change the role of a direct grant. */
function RoleModal({ roles, grant, onClose, onDone }: {
  roles: { role: Role; help: string }[]; grant: Grant; onClose: () => void; onDone: () => void;
}) {
  const [role, setRole] = useState<Role>(grant.role);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await api.patch(`/grants/${grant.id}`, { role });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }
  // A role outside the type's list (e.g. operator given before) stays choosable while it's the grant's.
  const choices = !roles.some((r) => r.role === grant.role)
    ? [{ role: grant.role, help: "As given; on this type it adds nothing to the role below it." }, ...roles] : roles;
  return (
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="grant-title">
      <ModalHeader labelId="grant-title" title={`Role of ${who(grant)}`} />
      <ModalBody>
        {error && <Alert variant="danger" isInline isPlain title={error} className="pf-v6-u-mb-md" />}
        <Form id="grant-form" onSubmit={(e) => void submit(e)}>
          <FormGroup label="Role" fieldId="grant-role" role="radiogroup">
            {choices.map((r) => (
              <Radio key={r.role} id={`grant-role-${r.role}`} name="grant-role" label={ROLE_LABELS[r.role]}
                description={r.help} isChecked={role === r.role} onChange={() => setRole(r.role)} />
            ))}
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="grant-form" isLoading={busy} isDisabled={busy || role === grant.role}>Save</Button>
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
  const roles = TYPE_ROLES[scope.type] ?? (["viewer", "use", "operator", "tester", "editor", "admin"] as Role[])
    .map((role) => ({ role, help: "" }));
  const [search, setSearch] = useState("");
  const [type, setType] = useState("all");
  const [role, setRole] = useState("all");
  const [editing, setEditing] = useState<Grant | null>(null);
  // The grant access page replaces the list while ?grant=new is in the URL.
  const [params, setParams] = useSearchParams();
  const granting = params.get("grant") === "new" && scope.canAdmin;
  const setGranting = (on: boolean) => setParams((old) => {
    const next = new URLSearchParams(old);
    if (on) next.set("grant", "new"); else next.delete("grant");
    return next;
  });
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
  const paging = usePaging(rows, JSON.stringify([search, type, role]));
  const shown = paging.shown;
  const total = grants.data?.length ?? 0;

  const [removing, setRemoving] = useState<Grant | null>(null);

  const source = (g: Grant) => {
    if (!g.inherited) return "Direct";
    const name = g.scope_name ? ` · ${g.scope_name}` : "";
    const text = <>{SCOPE_LABELS[g.scope_type]}{name}</>;
    return (
      <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }} flexWrap={{ default: "nowrap" }}>
        <LockIcon className="glodrik-muted" />
        {g.scope_type === "organization" ? <Link to="/organization">{text}</Link> : <span>{text}</span>}
      </Flex>
    );
  };

  if (granting) {
    return (
      <GrantAccessView scope={scope} roles={roles} grants={grants.data ?? []} organizationName={organizationName}
        backLabel={`${label} access`} onBack={() => setGranting(false)}
        onDone={() => { setGranting(false); grants.reload(); }} />
    );
  }

  return (
    <div className="glodrik-permissions">
      <div className="glodrik-permissions-main">
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}>
          <div>
            <Title headingLevel="h2" size="xl">{label} access</Title>
            <p className="glodrik-muted">Who can see, use and manage this {label.toLowerCase()}.</p>
          </div>
          {scope.canAdmin && <Button icon={<PlusIcon />} onClick={() => setGranting(true)}>Grant access</Button>}
        </Flex>
        <div className="glodrik-panel glodrik-permissions-banner">
          <ShieldIcon />
          <span>Organization admins have access through {organizationName ?? "the organization"}, and system admins everywhere.</span>
          <Link to="/organization">View organization</Link>
        </div>
        {grants.error && <Alert variant="danger" isInline isPlain title={grants.error} />}
        <div className="glodrik-panel">
          <Flex className="glodrik-permissions-toolbar" gap={{ default: "gapMd" }} alignItems={{ default: "alignItemsCenter" }}>
            <SearchInput aria-label="Find a user or group" placeholder="Find a user or group…" value={search}
              onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} style={{ flex: 1, minWidth: "14rem" }} />
            <ChoiceFilter label="Type" value={type} onChange={setType}
              options={[{ value: "all", label: "All" }, { value: "user", label: "Users" }, { value: "group", label: "Groups" }]} />
            <ChoiceFilter label="Role" value={role} onChange={setRole}
              options={[{ value: "all", label: "All" }, ...(["viewer", "use", "operator", "tester", "editor", "admin"] as Role[])
                .filter((r) => roles.some((x) => x.role === r) || grants.data?.some((g) => g.role === r))
                .map((r) => ({ value: r, label: ROLE_LABELS[r] }))]} />
          </Flex>
          <Table aria-label={`Access to ${scope.name}`} variant="compact" className="glodrik-permissions-table">
            <Thead><Tr><Th width={40}>Principal</Th><Th>Role</Th><Th>Access source</Th><Th modifier="fitContent" className="glodrik-row-action">Actions</Th></Tr></Thead>
            <Tbody>
              {shown.map((g) => (
                <Tr key={g.id}>
                  <Td dataLabel="Principal"><Principal g={g} /></Td>
                  <Td dataLabel="Role"><RoleTag role={g.role} /></Td>
                  <Td dataLabel="Access source">{source(g)}</Td>
                  <Td dataLabel="Actions" className="glodrik-row-action">
                    {g.inherited ? (
                      <Tooltip content={`Changed on the ${SCOPE_LABELS[g.scope_type].toLowerCase()}`}>
                        <span className="glodrik-muted" tabIndex={0}>Inherited</span>
                      </Tooltip>
                    ) : scope.canAdmin ? (
                      <Flex gap={{ default: "gapXs" }} flexWrap={{ default: "nowrap" }}>
                        <Tooltip content="Change the role">
                          <Button variant="plain" aria-label={`Change the role of ${who(g)}`} icon={<PencilAltIcon />}
                            onClick={() => setEditing(g)} />
                        </Tooltip>
                        <RowMenu g={g} onRemove={() => setRemoving(g)} />
                      </Flex>
                    ) : <span className="glodrik-muted">–</span>}
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
          {grants.data && !rows.length && (
            <p className="glodrik-muted glodrik-empty-row">
              {total ? "Nobody matches." : "Nobody has a role here yet, apart from organization and system admins."}
            </p>
          )}
        </div>
        <TableFooter {...paging.footer} noun={["assignment", "assignments"]} />
        {children}
      </div>
      <RolesCard label={label} roles={roles}
        note="Roles add up and are inherited downwards: a role on the organization or team applies here, too, and is changed there." />
      {removing && (
        <ConfirmModal title={`Remove the role of ${who(removing)}?`} confirm="Remove access"
          action={() => api.delete(`/grants/${removing.id}`)} onClose={() => setRemoving(null)}
          onDone={() => { setRemoving(null); grants.reload(); }}>
          {who(removing)} loses the {ROLE_LABELS[removing.role]} role on {scope.name}
          {removing.group_id ? ", for all its members" : ""}. Roles from the organization, team or a group stay.
        </ConfirmModal>
      )}
      {editing && (
        <RoleModal roles={roles} grant={editing} onClose={() => setEditing(null)}
          onDone={() => { setEditing(null); grants.reload(); }} />
      )}
    </div>
  );
}
