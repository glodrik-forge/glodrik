import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import {
  Alert, Button, EmptyState, EmptyStateBody, Flex, Form, FormGroup, Modal, ModalBody, ModalFooter, ModalHeader,
  Popover, Radio, SearchInput, Toolbar, ToolbarContent, ToolbarGroup, ToolbarItem, Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import ArrowRightIcon from "@patternfly/react-icons/dist/esm/icons/arrow-right-icon";
import KeyIcon from "@patternfly/react-icons/dist/esm/icons/key-icon";
import LockIcon from "@patternfly/react-icons/dist/esm/icons/lock-icon";
import OutlinedQuestionCircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-question-circle-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import UserIcon from "@patternfly/react-icons/dist/esm/icons/user-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import { api, type Grant, type Role, type ScopeType } from "../api";
import { ChartCard, HBars, useChartTokens } from "../charts";
import { toneClass } from "../kindIcons";
import { FilterSelect } from "./FilterSelect";
import { RowActions } from "./RowActions";
import { TableFooter, usePaging } from "./TableFooter";
import { principalName, ROLE_LABELS, shareable, type Scope } from "./Access";
import { GrantAccessView, initials } from "./GrantAccess";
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

export const SCOPE_LABELS: Record<ScopeType, string> = {
  organization: "Organization", team: "Team", folder: "Folder", template: "Template", credential: "Credential",
  gateway: "Gateway", inventory: "Inventory", project: "Project", execution_environment: "Execution environment",
};

const who = principalName;

function RoleTag({ role }: { role: Role }) {
  return <span className="glodrik-role">{ROLE_LABELS[role]}</span>;
}

function Principal({ g }: { g: Grant }) {
  const sub = g.grantee_team_id ? "Team · its objects may use it"
    : g.group_id ? `Group · ${g.group_member_count ?? 0} member${g.group_member_count === 1 ? "" : "s"}`
      : `User · ${g.username}`;
  return (
    <Flex gap={{ default: "gapMd" }} alignItems={{ default: "alignItemsCenter" }} flexWrap={{ default: "nowrap" }}>
      {g.group_id || g.grantee_team_id
        ? <span className="glodrik-principal-icon" aria-hidden><UsersIcon /></span>
        : <span className="glodrik-avatar" aria-hidden>{initials(who(g))}</span>}
      <div>
        <div className="glodrik-strong">{who(g)}</div>
        <div className="glodrik-muted glodrik-small">{sub}</div>
      </div>
    </Flex>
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

/** The roles of the type, how they're inherited and who has access anyway: beside the Role filter. */
function RolesHelp({ label, roles, organizationName }: {
  label: string; roles: { role: Role; help: string }[]; organizationName?: string;
}) {
  return (
    <Popover headerContent={`${label} roles`} maxWidth="28rem" bodyContent={(
      <div className="glodrik-roles-help">
        {roles.some((r) => r.help) && (
          <ol className="glodrik-role-ladder">
            {roles.map((r) => <li key={r.role}><span className="glodrik-role">{ROLE_LABELS[r.role]}</span><span>{r.help}</span></li>)}
          </ol>
        )}
        <p>Roles add up and are inherited downwards: a role on the organization or team applies here, too, and is changed there.</p>
        <p>Organization admins have access through {organizationName ?? "the organization"}, and system admins everywhere.</p>
        <Link to="/organization" className="glodrik-open-list">View organization<ArrowRightIcon aria-hidden /></Link>
      </div>
    )}>
      <Button variant="link" icon={<OutlinedQuestionCircleIcon />}>About {label.toLowerCase()} roles</Button>
    </Popover>
  );
}

const TYPE_OPTIONS = [{ value: "user", label: "Users" }, { value: "group", label: "Groups" }];
const TEAM_OPTION = { value: "team", label: "Teams" };
const SOURCE_OPTIONS = [{ value: "direct", label: "Direct" }, { value: "inherited", label: "Inherited" }];
const ALL_ROLES: Role[] = ["viewer", "use", "operator", "tester", "editor", "admin"];
/** The overview's tiles: each sets its filter to itself, or clears it. */
const TILES = [
  { value: "direct", label: "Direct", icon: KeyIcon, filter: "source" },
  { value: "inherited", label: "Inherited", icon: LockIcon, filter: "source" },
  { value: "user", label: "Users", icon: UserIcon, filter: "type" },
  { value: "group", label: "Groups", icon: UsersIcon, filter: "type" },
] as const;
const TEAM_TILE = { value: "team", label: "Teams", icon: UsersIcon, filter: "type" } as const;
const ACCESS = toneClass("automation");
const typeOf = (g: Grant) => (g.grantee_team_id ? "team" : g.group_id ? "group" : "user");
const sourceOf = (g: Grant) => (g.inherited ? "inherited" : "direct");

/**
 * Who has access to an object, its own grants and those inherited from above (organization, team, folders): tiles
 * and a chart of the roles that filter the list, then the list; admins grant, change and remove the object's own.
 * children: further sections below the list (e.g. webhook secrets).
 */
export function PermissionsView({ scope, organizationName, children }: {
  scope: Scope; organizationName?: string; children?: React.ReactNode;
}) {
  const grants = useLoad((s) => api.get<Grant[]>(
    `/grants?scope_type=${scope.type}&scope_id=${scope.id}&inherited=true`, s), [scope.type, scope.id]);
  const roles = TYPE_ROLES[scope.type] ?? ALL_ROLES.map((role) => ({ role, help: "" }));
  const t = useChartTokens();
  const [search, setSearch] = useState("");
  const [types, setTypes] = useState<string[]>([]);
  const [chosenRoles, setChosenRoles] = useState<string[]>([]);
  const [sources, setSources] = useState<string[]>([]);
  const [editing, setEditing] = useState<Grant | null>(null);
  const [removing, setRemoving] = useState<Grant | null>(null);
  // The grant access page replaces the list while ?grant=new is in the URL.
  const [params, setParams] = useSearchParams();
  const granting = params.get("grant") === "new" && scope.canAdmin;
  const setGranting = (on: boolean) => setParams((old) => {
    const next = new URLSearchParams(old);
    if (on) next.set("grant", "new"); else next.delete("grant");
    return next;
  });
  const label = SCOPE_LABELS[scope.type];
  const all = grants.data ?? [];
  const canShare = shareable(scope);

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return all
      .filter((g) => (!q || [g.group_name, g.username, g.user_display_name].some((x) => x?.toLowerCase().includes(q)))
        && (!types.length || types.includes(typeOf(g)))
        && (!chosenRoles.length || chosenRoles.includes(g.role))
        && (!sources.length || sources.includes(sourceOf(g))))
      // Direct first, then inherited from the nearest; by name within.
      .sort((a, b) => Number(a.inherited) - Number(b.inherited) || who(a).localeCompare(who(b)));
  }, [all, search, types, chosenRoles, sources]);
  const paging = usePaging(rows, JSON.stringify([search, types, chosenRoles, sources]));
  const filtered = !!(search.trim() || types.length || chosenRoles.length || sources.length);
  const clearFilters = () => { setSearch(""); setTypes([]); setChosenRoles([]); setSources([]); };

  // The type's roles, and any other one a grant has (e.g. operator given before).
  const shownRoles = ALL_ROLES.filter((r) => roles.some((x) => x.role === r) || all.some((g) => g.role === r));
  const roleOptions = shownRoles.map((r) => ({ value: r, label: ROLE_LABELS[r] }));
  const pickRole = (i: number) => {
    const r = shownRoles[i];
    if (r) setChosenRoles(chosenRoles.length === 1 && chosenRoles[0] === r ? [] : [r]);
  };

  const source = (g: Grant) => {
    if (!g.inherited) return "Direct";
    const name = g.scope_name ? ` · ${g.scope_name}` : "";
    const text = <>{SCOPE_LABELS[g.scope_type]}{name}</>;
    return (
      <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }} flexWrap={{ default: "nowrap" }}>
        <Tooltip content={`Changed on the ${SCOPE_LABELS[g.scope_type].toLowerCase()}`}>
          <LockIcon className={ACCESS} tabIndex={0} aria-label="Inherited" />
        </Tooltip>
        {g.scope_type === "organization" ? <Link to="/organization">{text}</Link> : <span>{text}</span>}
      </Flex>
    );
  };

  if (granting) {
    return (
      <GrantAccessView scope={scope} roles={roles} grants={all} organizationName={organizationName}
        onBack={() => setGranting(false)}
        onDone={() => { setGranting(false); grants.reload(); }} />
    );
  }

  return (
    <div className="glodrik-permissions">
      {grants.error && <Alert variant="danger" isInline isPlain title={grants.error} />}
      <div className="glodrik-tab-overview glodrik-access-overview">
        <section className={`glodrik-panel glodrik-tiles glodrik-access-tiles${canShare ? " glodrik-access-tiles-5" : ""}`}
          aria-label="Assignments">
          {(canShare ? [...TILES, TEAM_TILE] : TILES).map((x) => {
            const n = all.filter((g) => (x.filter === "type" ? typeOf(g) : sourceOf(g)) === x.value).length;
            const [chosen, set] = x.filter === "type" ? [types, setTypes] : [sources, setSources];
            const on = chosen.length === 1 && chosen[0] === x.value;
            const Icon = x.icon;
            return (
              <button key={x.value} type="button" className="glodrik-tile" aria-pressed={on}
                aria-label={`${x.label}: ${n}`} onClick={() => set(on ? [] : [x.value])}>
                <Icon className={ACCESS} aria-hidden />
                <span className="glodrik-tile-count">{n}</span>
                <span>{x.label}</span>
              </button>
            );
          })}
        </section>
        <ChartCard title="Assignments by role" subtitle={`${all.length} assignment${all.length === 1 ? "" : "s"}`}>
          <HBars label="Assignments per role; select one to filter the list"
            categories={shownRoles.map((r) => ROLE_LABELS[r])}
            series={[{ key: "assignments", label: "Assignments", color: t.blue,
              data: shownRoles.map((r) => all.filter((g) => g.role === r).length) }]}
            height={Math.max(80, shownRoles.length * 26)} onBarClick={pickRole}
            chosen={shownRoles.flatMap((r, i) => (chosenRoles.includes(r) ? [i] : []))} />
        </ChartCard>
      </div>
      <div>
        <div className="glodrik-panel">
          <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
            <ToolbarContent>
              <ToolbarItem>
                <SearchInput aria-label="Find a user or group" placeholder="Find a user or group…" value={search}
                  onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} />
              </ToolbarItem>
              <ToolbarGroup variant="filter-group">
                <FilterSelect category="Type" options={canShare ? [...TYPE_OPTIONS, TEAM_OPTION] : TYPE_OPTIONS}
                  chosen={types} onChange={setTypes} />
                <FilterSelect category="Role" options={roleOptions} chosen={chosenRoles} onChange={setChosenRoles} />
                <FilterSelect category="Source" options={SOURCE_OPTIONS} chosen={sources} onChange={setSources} />
              </ToolbarGroup>
              <ToolbarItem>
                <RolesHelp label={label} roles={roles} organizationName={organizationName} />
              </ToolbarItem>
              {scope.canAdmin && (
                <ToolbarItem align={{ default: "alignEnd" }}>
                  <Button variant="secondary" icon={<PlusIcon />} onClick={() => setGranting(true)}>Grant access</Button>
                </ToolbarItem>
              )}
            </ToolbarContent>
          </Toolbar>
          <Table aria-label={`Access to ${scope.name}`} variant="compact" className="glodrik-permissions-table">
            <Thead><Tr><Th width={40}>Principal</Th><Th>Role</Th><Th>Access source</Th><Th screenReaderText="Actions" /></Tr></Thead>
            <Tbody>
              {paging.shown.map((g) => (
                <Tr key={g.id}>
                  <Td dataLabel="Principal"><Principal g={g} /></Td>
                  <Td dataLabel="Role"><RoleTag role={g.role} /></Td>
                  <Td dataLabel="Access source">{source(g)}</Td>
                  <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                    {!g.inherited && scope.canAdmin && (
                      <RowActions name={who(g)} edit={!g.grantee_team_id && (() => setEditing(g))}
                        more={[{ label: g.grantee_team_id ? "Stop sharing" : "Remove access", danger: true,
                          onClick: () => setRemoving(g) }]} />
                    )}
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
          {grants.data && !rows.length && (
            <EmptyState titleText={all.length ? "Nobody matches" : "Nobody has a role here yet"} headingLevel="h2" variant="sm">
              {filtered && (
                <EmptyStateBody><Button variant="link" isInline onClick={clearFilters}>Clear the filters</Button></EmptyStateBody>
              )}
            </EmptyState>
          )}
        </div>
        <TableFooter {...paging.footer} />
      </div>
      {children}
      {removing && (
        removing.grantee_team_id ? (
          <ConfirmModal title={`Stop sharing with team ${who(removing)}?`} confirm="Stop sharing"
            action={() => api.delete(`/grants/${removing.id}`)} onClose={() => setRemoving(null)}
            onDone={() => { setRemoving(null); grants.reload(); }}>
            Its objects can't use {scope.name} anymore; while one does, it stays shared.
          </ConfirmModal>
        ) : (
          <ConfirmModal title={`Remove the role of ${who(removing)}?`} confirm="Remove access"
            action={() => api.delete(`/grants/${removing.id}`)} onClose={() => setRemoving(null)}
            onDone={() => { setRemoving(null); grants.reload(); }}>
            {who(removing)} loses the {ROLE_LABELS[removing.role]} role on {scope.name}
            {removing.group_id ? ", for all its members" : ""}. Roles from the organization, team or a group stay.
          </ConfirmModal>
        )
      )}
      {editing && (
        <RoleModal roles={roles} grant={editing} onClose={() => setEditing(null)}
          onDone={() => { setEditing(null); grants.reload(); }} />
      )}
    </div>
  );
}
