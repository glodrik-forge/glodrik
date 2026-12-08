// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  Flex,
  Form,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  Popover,
  Radio,
  SearchInput,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import CheckIcon from "@patternfly/react-icons/dist/esm/icons/check-icon";
import KeyIcon from "@patternfly/react-icons/dist/esm/icons/key-icon";
import LockIcon from "@patternfly/react-icons/dist/esm/icons/lock-icon";
import OutlinedQuestionCircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-question-circle-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import UserIcon from "@patternfly/react-icons/dist/esm/icons/user-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api, type Grant, type Role, type ScopeType } from "../api";
import { ChartCard, HBars, useChartTokens } from "../charts";
import { KIND_ICONS, scopeTone, toneClass } from "../kindIcons";

const GroupIcon = KIND_ICONS.group;
const TeamIcon = KIND_ICONS.team;

import { principalName, ROLE_LABELS, type Scope, shareable } from "./Access";
import { ConfirmModal } from "./ConfirmModal";
import { FilterSelect } from "./FilterSelect";
import { GrantAccessModal, initials } from "./GrantAccess";
import { RowActions } from "./RowActions";
import { TableFooter, usePaging } from "./TableFooter";
import { useLoad } from "./useLoad";
import "./permissions.css";
import { useSort } from "../components/useSort";

/** The roles that mean something on an object type, from least to most, with what each allows there. */
export const TYPE_ROLES: Partial<Record<ScopeType, { role: Role; help: string }[]>> = {
  project: [
    {
      role: "viewer",
      help: "Sees the project, its settings, the content of its syncs, its syncs and jobs.",
    },
    { role: "use", help: "Viewer, and syncs it and uses it in job templates." },
    { role: "editor", help: "Use, and changes its settings and deletes it." },
    { role: "admin", help: "Editor, and manages who has access and its webhook secrets." },
  ],
  namespace: [
    { role: "viewer", help: "Sees its collections and installs them." },
    {
      role: "editor",
      help: "Viewer, and publishes, uploads, deprecates and deletes collections, roles and versions.",
    },
    { role: "admin", help: "Editor, and manages who has access." },
  ],
};

export const SCOPE_LABELS: Record<ScopeType, string> = {
  organization: "Organization",
  team: "Team",
  folder: "Folder",
  template: "Template",
  credential: "Credential",
  gateway: "Gateway",
  inventory: "Inventory",
  project: "Project",
  execution_environment: "Execution environment",
  namespace: "Namespace",
};

const who = principalName;

function RoleTag({ role }: { role: Role }) {
  return <span className="glodrik-role">{ROLE_LABELS[role]}</span>;
}

/** tone: the object's kind's colour class (toneClass), as the tiles. */
function Principal({ g, tone }: { g: Grant; tone: string }) {
  const sub = g.grantee_team_id
    ? "Team · its objects may use it"
    : g.group_id
      ? `Group · ${g.group_member_count ?? 0} member${g.group_member_count === 1 ? "" : "s"}`
      : `User · ${g.username}`;
  return (
    <Flex
      gap={{ default: "gapMd" }}
      alignItems={{ default: "alignItemsCenter" }}
      flexWrap={{ default: "nowrap" }}
    >
      {g.group_id || g.grantee_team_id ? (
        <span className={`glodrik-principal-icon ${tone}`} aria-hidden>
          {g.group_id ? <GroupIcon /> : <TeamIcon />}
        </span>
      ) : (
        <span className="glodrik-avatar" aria-hidden>
          {initials(who(g))}
        </span>
      )}
      <div>
        <div className="glodrik-strong">{who(g)}</div>
        <div className="glodrik-muted glodrik-small">{sub}</div>
      </div>
    </Flex>
  );
}

/** A dialog's grant (Remove access, Edit role): who, as a bordered row, with the role at the right. */
function GrantRow({ g, label, tone }: { g: Grant; label: string; tone: string }) {
  return (
    <ul className="glodrik-panel glodrik-dialog-list" aria-label={label}>
      <li>
        {g.group_id || g.grantee_team_id ? (
          <span className={`glodrik-principal-icon glodrik-group-icon ${tone}`} aria-hidden>
            {g.group_id ? <GroupIcon /> : <TeamIcon />}
          </span>
        ) : (
          <span className="glodrik-avatar" aria-hidden>
            {initials(who(g))}
          </span>
        )}
        <span className="glodrik-break">
          <span className="glodrik-strong">{who(g)}</span>
          {g.user_id && g.username !== who(g) && (
            <span className="glodrik-muted"> · {g.username}</span>
          )}
          {g.group_id && (
            <span className="glodrik-muted">
              {" "}
              · {g.group_member_count ?? 0} member{g.group_member_count === 1 ? "" : "s"}
            </span>
          )}
        </span>
        <span className="glodrik-dialog-chip">
          <RoleTag role={g.role} />
        </span>
      </li>
    </ul>
  );
}

/** Change the role of a direct grant, after the dialog blueprint: the grant, then the roles to choose from. */
function RoleModal({
  roles,
  grant,
  tone,
  onClose,
  onDone,
}: {
  roles: { role: Role; help: string }[];
  grant: Grant;
  tone: string;
  onClose: () => void;
  onDone: () => void;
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
    ? [
        { role: grant.role, help: "As given; on this type it adds nothing to the role below it." },
        ...roles,
      ]
    : roles;
  return (
    <Modal
      isOpen
      onClose={busy ? undefined : onClose}
      variant="small"
      aria-labelledby="grant-title"
    >
      <ModalHeader labelId="grant-title" title="Edit role" />
      <ModalBody className="glodrik-dialog-body">
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        <GrantRow g={grant} label="Assignment" tone={tone} />
        <Form id="grant-form" onSubmit={(e) => void submit(e)}>
          <ul
            className="glodrik-panel glodrik-dialog-list glodrik-role-choices"
            // biome-ignore lint/a11y/noNoninteractiveElementToInteractiveRole: the ARIA listbox and radiogroup patterns on a list
            role="radiogroup"
            aria-label="Role"
          >
            {choices.map((r) => (
              <li key={r.role} className={role === r.role ? "glodrik-role-chosen" : undefined}>
                <Radio
                  id={`grant-role-${r.role}`}
                  name="grant-role"
                  label={ROLE_LABELS[r.role]}
                  description={r.help}
                  isChecked={role === r.role}
                  onChange={() => setRole(r.role)}
                />
              </li>
            ))}
          </ul>
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          form="grant-form"
          icon={<CheckIcon />}
          isLoading={busy}
          isDisabled={busy || role === grant.role}
        >
          Save
        </Button>
      </ModalFooter>
    </Modal>
  );
}

/** The roles of the type, how they're inherited and who has access anyway: beside the Role filter. */
function RolesHelp({
  label,
  roles,
  organizationName,
}: {
  label: string;
  roles: { role: Role; help: string }[];
  organizationName?: string;
}) {
  return (
    <Popover
      headerContent={`${label} roles`}
      maxWidth="28rem"
      bodyContent={
        <div className="glodrik-roles-help">
          {roles.some((r) => r.help) && (
            <ol className="glodrik-role-ladder">
              {roles.map((r) => (
                <li key={r.role}>
                  <span className="glodrik-role">{ROLE_LABELS[r.role]}</span>
                  <span>{r.help}</span>
                </li>
              ))}
            </ol>
          )}
          <p>
            Roles add up and are inherited downwards: a role on the organization or team applies
            here, too, and is changed there.
          </p>
          <p>
            Organization admins have access through{" "}
            <Link to="/organization">{organizationName ?? "the organization"}</Link>, and system
            admins everywhere.
          </p>
        </div>
      }
    >
      <Button variant="link" icon={<OutlinedQuestionCircleIcon />}>
        About {label.toLowerCase()} roles
      </Button>
    </Popover>
  );
}

const TYPE_OPTIONS = [
  { value: "user", label: "Users" },
  { value: "group", label: "Groups" },
];
const TEAM_OPTION = { value: "team", label: "Teams" };
const SOURCE_OPTIONS = [
  { value: "direct", label: "Direct" },
  { value: "inherited", label: "Inherited" },
];
const ALL_ROLES: Role[] = ["viewer", "use", "operator", "tester", "editor", "admin"];
/** The overview's tiles: each sets its filter to itself, or clears it. */
const TILES = [
  { value: "direct", label: "Direct", icon: KeyIcon, filter: "source" },
  { value: "inherited", label: "Inherited", icon: LockIcon, filter: "source" },
  { value: "user", label: "Users", icon: UserIcon, filter: "type" },
  { value: "group", label: "Groups", icon: GroupIcon, filter: "type" },
] as const;
const TEAM_TILE = { value: "team", label: "Teams", icon: TeamIcon, filter: "type" } as const;
const typeOf = (g: Grant) => (g.grantee_team_id ? "team" : g.group_id ? "group" : "user");
const sourceOf = (g: Grant) => (g.inherited ? "inherited" : "direct");

/**
 * Who has access to an object, its own grants and those inherited from above (organization, team, folders): tiles
 * and a chart of the roles that filter the list, then the list; admins grant, change and remove the object's own.
 * children: further sections below the list (e.g. webhook secrets).
 */
export function PermissionsView({
  scope,
  organizationName,
  children,
  compact,
}: {
  scope: Scope;
  organizationName?: string;
  children?: React.ReactNode;
  /** In a dialog (AccessModal): the list only, without the tiles and the chart. */
  compact?: boolean;
}) {
  const grants = useLoad(
    (s) =>
      api.get<Grant[]>(`/grants?scope_type=${scope.type}&scope_id=${scope.id}&inherited=true`, s),
    [scope.type, scope.id],
  );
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
  const setGranting = (on: boolean) =>
    setParams((old) => {
      const next = new URLSearchParams(old);
      if (on) next.set("grant", "new");
      else next.delete("grant");
      return next;
    });
  const label = SCOPE_LABELS[scope.type];
  // In the object's colour: teal on infrastructure, blue on automation, silver on the organization and its teams.
  const tone = scopeTone(scope.type);
  const toneIcon = toneClass(tone);
  const all = grants.data ?? [];
  const canShare = shareable(scope);

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (
      all
        .filter(
          (g) =>
            (!q ||
              [g.group_name, g.username, g.user_display_name].some((x) =>
                x?.toLowerCase().includes(q),
              )) &&
            (!types.length || types.includes(typeOf(g))) &&
            (!chosenRoles.length || chosenRoles.includes(g.role)) &&
            (!sources.length || sources.includes(sourceOf(g))),
        )
        // Direct first, then inherited from the nearest; by name within.
        .sort((a, b) => Number(a.inherited) - Number(b.inherited) || who(a).localeCompare(who(b)))
    );
  }, [all, search, types, chosenRoles, sources]);
  const { sorted, th } = useSort(rows, {
    principal: (g) => who(g),
    role: (g) => ALL_ROLES.indexOf(g.role),
    source: (g) => (g.inherited ? `${g.scope_type} ${g.scope_name ?? ""}` : ""),
  });
  const paging = usePaging(sorted, JSON.stringify([search, types, chosenRoles, sources]));
  const filtered = !!(search.trim() || types.length || chosenRoles.length || sources.length);
  const clearFilters = () => {
    setSearch("");
    setTypes([]);
    setChosenRoles([]);
    setSources([]);
  };

  // The type's roles, and any other one a grant has (e.g. operator given before).
  const shownRoles = ALL_ROLES.filter(
    (r) => roles.some((x) => x.role === r) || all.some((g) => g.role === r),
  );
  const roleOptions = shownRoles.map((r) => ({ value: r, label: ROLE_LABELS[r] }));
  const pickRole = (i: number) => {
    const r = shownRoles[i];
    if (r) setChosenRoles(chosenRoles.length === 1 && chosenRoles[0] === r ? [] : [r]);
  };

  const source = (g: Grant) => {
    if (!g.inherited) return "Direct";
    if (g.scope_type === "system") {
      return (
        <Flex
          gap={{ default: "gapSm" }}
          alignItems={{ default: "alignItemsCenter" }}
          flexWrap={{ default: "nowrap" }}
        >
          <Tooltip content="Changed on the user">
            <LockIcon className={toneIcon} tabIndex={0} aria-label="Inherited" />
          </Tooltip>
          <span>System admin</span>
        </Flex>
      );
    }
    const name = g.scope_name ? ` · ${g.scope_name}` : "";
    const text = (
      <>
        {SCOPE_LABELS[g.scope_type]}
        {name}
      </>
    );
    return (
      <Flex
        gap={{ default: "gapSm" }}
        alignItems={{ default: "alignItemsCenter" }}
        flexWrap={{ default: "nowrap" }}
      >
        <Tooltip content={`Changed on the ${SCOPE_LABELS[g.scope_type].toLowerCase()}`}>
          <LockIcon className={toneIcon} tabIndex={0} aria-label="Inherited" />
        </Tooltip>
        {g.scope_type === "organization" ? (
          <Link to="/organization">{text}</Link>
        ) : (
          <span>{text}</span>
        )}
      </Flex>
    );
  };

  return (
    <div className="glodrik-permissions">
      {granting && (
        <GrantAccessModal
          scope={scope}
          roles={roles}
          grants={all}
          onClose={() => setGranting(false)}
          onDone={() => {
            setGranting(false);
            grants.reload();
          }}
        />
      )}
      {grants.error && <Alert variant="danger" isInline isPlain title={grants.error} />}
      {!compact && (
        <div className="glodrik-tab-overview glodrik-access-overview">
          <section
            className={`glodrik-panel glodrik-tiles glodrik-access-tiles${canShare ? " glodrik-access-tiles-5" : ""}`}
            aria-label="Assignments"
          >
            {(canShare ? [...TILES, TEAM_TILE] : TILES).map((x) => {
              const n = all.filter(
                (g) => (x.filter === "type" ? typeOf(g) : sourceOf(g)) === x.value,
              ).length;
              const [chosen, set] = x.filter === "type" ? [types, setTypes] : [sources, setSources];
              const on = chosen.length === 1 && chosen[0] === x.value;
              const Icon = x.icon;
              return (
                <button
                  key={x.value}
                  type="button"
                  className="glodrik-tile"
                  aria-pressed={on}
                  aria-label={`${x.label}: ${n}`}
                  onClick={() => set(on ? [] : [x.value])}
                >
                  <Icon className={toneIcon} aria-hidden />
                  <span className="glodrik-tile-count">{n}</span>
                  <span>{x.label}</span>
                </button>
              );
            })}
          </section>
          <ChartCard
            title="Assignments by role"
            subtitle={`${all.length} assignment${all.length === 1 ? "" : "s"}`}
          >
            <HBars
              label="Assignments per role; select one to filter the list"
              categories={shownRoles.map((r) => ROLE_LABELS[r])}
              series={[
                {
                  key: "assignments",
                  label: "Assignments",
                  color: { automation: t.blue, infra: t.teal, library: t.library, admin: t.admin }[
                    tone
                  ],
                  data: shownRoles.map((r) => all.filter((g) => g.role === r).length),
                },
              ]}
              height={Math.max(80, shownRoles.length * 26)}
              onBarClick={pickRole}
              chosen={shownRoles.flatMap((r, i) => (chosenRoles.includes(r) ? [i] : []))}
            />
          </ChartCard>
        </div>
      )}
      <div>
        <div className="glodrik-panel">
          <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
            <ToolbarContent>
              <ToolbarItem>
                <SearchInput
                  aria-label="Find a user or group"
                  placeholder="Find a user or group…"
                  value={search}
                  onChange={(_e, v) => setSearch(v)}
                  onClear={() => setSearch("")}
                />
              </ToolbarItem>
              <ToolbarGroup variant="filter-group">
                <FilterSelect
                  category="Type"
                  options={canShare ? [...TYPE_OPTIONS, TEAM_OPTION] : TYPE_OPTIONS}
                  chosen={types}
                  onChange={setTypes}
                />
                <FilterSelect
                  category="Role"
                  options={roleOptions}
                  chosen={chosenRoles}
                  onChange={setChosenRoles}
                />
                <FilterSelect
                  category="Source"
                  options={SOURCE_OPTIONS}
                  chosen={sources}
                  onChange={setSources}
                />
              </ToolbarGroup>
              <ToolbarItem>
                <RolesHelp label={label} roles={roles} organizationName={organizationName} />
              </ToolbarItem>
              {scope.canAdmin && (
                <ToolbarItem align={{ default: "alignEnd" }}>
                  <Button variant="secondary" icon={<PlusIcon />} onClick={() => setGranting(true)}>
                    Grant access
                  </Button>
                </ToolbarItem>
              )}
            </ToolbarContent>
          </Toolbar>
          <Table
            aria-label={`Access to ${scope.name}`}
            variant="compact"
            className="glodrik-permissions-table"
          >
            <Thead>
              <Tr>
                <Th sort={th("principal")} width={40}>
                  Principal
                </Th>
                <Th sort={th("role")}>Role</Th>
                <Th sort={th("source")}>Access source</Th>
                <Th screenReaderText="Actions" />
              </Tr>
            </Thead>
            <Tbody>
              {paging.shown.map((g) => (
                <Tr key={g.id}>
                  <Td dataLabel="Principal">
                    <Principal g={g} tone={toneIcon} />
                  </Td>
                  <Td dataLabel="Role">
                    <RoleTag role={g.role} />
                  </Td>
                  <Td dataLabel="Access source">{source(g)}</Td>
                  <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                    {!g.inherited && scope.canAdmin && (
                      <RowActions
                        name={who(g)}
                        edit={!g.grantee_team_id && (() => setEditing(g))}
                        more={[
                          {
                            label: g.grantee_team_id ? "Stop sharing" : "Remove access",
                            danger: true,
                            onClick: () => setRemoving(g),
                          },
                        ]}
                      />
                    )}
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
          {grants.data && !rows.length && (
            <EmptyState
              titleText={all.length ? "Nobody matches" : "Nobody has a role here yet"}
              headingLevel="h2"
              variant="sm"
            >
              {filtered && (
                <EmptyStateBody>
                  <Button variant="link" isInline onClick={clearFilters}>
                    Clear the filters
                  </Button>
                </EmptyStateBody>
              )}
            </EmptyState>
          )}
        </div>
        <TableFooter {...paging.footer} />
      </div>
      {children}
      {removing && (
        <ConfirmModal
          title={removing.grantee_team_id ? "Stop sharing?" : "Remove access?"}
          confirm={removing.grantee_team_id ? "Stop sharing" : "Remove access"}
          icon={<TrashIcon />}
          action={() => api.delete(`/grants/${removing.id}`)}
          onClose={() => setRemoving(null)}
          onDone={() => {
            setRemoving(null);
            grants.reload();
          }}
        >
          <GrantRow
            g={removing}
            label={removing.grantee_team_id ? "Team" : "Assignment"}
            tone={toneIcon}
          />
          <p>
            {removing.grantee_team_id ? (
              <>Its objects can't use {scope.name} anymore; while one does, it stays shared.</>
            ) : removing.group_id ? (
              <>
                All its members lose this role on {scope.name}; their roles from the organization, a
                team or another group stay.
              </>
            ) : (
              <>
                The role on {scope.name} goes; roles from the organization, a team or a group stay.
              </>
            )}
          </p>
        </ConfirmModal>
      )}
      {editing && (
        <RoleModal
          roles={roles}
          grant={editing}
          tone={toneIcon}
          onClose={() => setEditing(null)}
          onDone={() => {
            setEditing(null);
            grants.reload();
          }}
        />
      )}
    </div>
  );
}

/** Access to a place without a page of its own (a team or folder in the Templates tree): the Permissions tab's list
 * in a dialog, as NotificationsModal is for notifications. */
export function AccessModal({
  scope,
  organizationName,
  onClose,
}: {
  scope: Scope;
  organizationName?: string;
  onClose: () => void;
}) {
  return (
    <Modal isOpen onClose={onClose} variant="large" aria-labelledby="access-title">
      <ModalHeader title={`Access to ${scope.name}`} labelId="access-title" />
      <ModalBody className="glodrik-dialog-body">
        <PermissionsView scope={scope} organizationName={organizationName} compact />
      </ModalBody>
    </Modal>
  );
}
