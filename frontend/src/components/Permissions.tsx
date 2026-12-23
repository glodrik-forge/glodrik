// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  Flex,
  Modal,
  ModalBody,
  ModalHeader,
  Popover,
  SearchInput,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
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

import { assignmentPermissions } from "../removals";
import {
  GrantRole,
  PermissionLabels,
  principalName,
  ROLE_LABELS,
  type Scope,
  shareable,
} from "./Access";
import { ConfirmModal, DialogObject } from "./ConfirmModal";
import { EditPermissionsModal, savePermissions } from "./EditPermissions";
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

function GrantRow({
  g,
  label,
  tone,
  permissions,
}: {
  g: Grant;
  label: string;
  tone: string;
  permissions?: ReturnType<typeof assignmentPermissions>;
}) {
  const name = who(g);
  return (
    <DialogObject
      label={label}
      name={name}
      icon={
        g.group_id || g.grantee_team_id ? (
          <span className={`glodrik-principal-icon glodrik-group-icon ${tone}`} aria-hidden>
            {g.group_id ? <GroupIcon /> : <TeamIcon />}
          </span>
        ) : (
          <span className="glodrik-avatar" aria-hidden>
            {initials(name)}
          </span>
        )
      }
      detail={g.user_id && g.username !== name ? g.username : undefined}
      chip={
        permissions?.restricted ? (
          <PermissionLabels permissions={permissions.effective} />
        ) : (
          <GrantRole g={g} />
        )
      }
    />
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
            Removed permissions are gone here and below, also where a role is given further down.
            Admins keep everything.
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
const EMPTY_GRANTS: Grant[] = [];
const ALL_ROLES: Role[] = ["viewer", "use", "operator", "tester", "editor", "admin"];
const CUSTOM_PERMISSIONS = { value: "custom", label: "Custom permissions" };
const isRole = (g: Grant): g is Grant & { role: Role } => g.role !== "removal";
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
  const [deleting, setDeleting] = useState<Grant | null>(null);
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
  const all = grants.data ?? EMPTY_GRANTS;
  const canShare = shareable(scope);
  const permissions = useMemo(
    () =>
      new Map(
        all.map((g) => [
          g.id,
          assignmentPermissions(all, g, { type: scope.type, ownerTeam: scope.ownerTeam }),
        ]),
      ),
    [all, scope.type, scope.ownerTeam],
  );
  const assignments = all.filter((g) => {
    const access = permissions.get(g.id);
    return access?.restricted ? access.canonical === g : isRole(g);
  });
  const permissionRole = (g: Grant) =>
    permissions.get(g.id)?.restricted ? CUSTOM_PERMISSIONS.value : g.role;
  const refresh = () => {
    setEditing(null);
    setRemoving(null);
    setDeleting(null);
    grants.reload();
  };

  const query = search.trim().toLowerCase();
  const rows = assignments
    .filter(
      (g) =>
        (!query ||
          [g.group_name, g.username, g.user_display_name].some((x) =>
            x?.toLowerCase().includes(query),
          )) &&
        (!types.length || types.includes(typeOf(g))) &&
        (!chosenRoles.length || chosenRoles.includes(permissionRole(g))) &&
        (!sources.length || sources.includes(sourceOf(g))),
    )
    .sort((a, b) => Number(a.inherited) - Number(b.inherited) || who(a).localeCompare(who(b)));
  const { sorted, th } = useSort(rows, {
    principal: (g) => who(g),
    role: (g) => (permissions.get(g.id)?.restricted || !isRole(g) ? -1 : ALL_ROLES.indexOf(g.role)),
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
  const roleOptions = [
    ...shownRoles.map((r) => ({ value: r, label: ROLE_LABELS[r] })),
    ...(assignments.some((g) => permissions.get(g.id)?.restricted) ? [CUSTOM_PERMISSIONS] : []),
  ];
  const pickRole = (i: number) => {
    const r = roleOptions[i]?.value;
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
              const n = assignments.filter(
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
            subtitle={`${assignments.length} assignment${assignments.length === 1 ? "" : "s"}`}
          >
            <HBars
              label="Assignments per role; select one to filter the list"
              categories={roleOptions.map((option) => option.label)}
              series={[
                {
                  key: "assignments",
                  label: "Assignments",
                  color: { automation: t.blue, infra: t.teal, library: t.library, admin: t.admin }[
                    tone
                  ],
                  data: roleOptions.map(
                    ({ value }) => assignments.filter((g) => permissionRole(g) === value).length,
                  ),
                },
              ]}
              height={Math.max(80, roleOptions.length * 26)}
              onBarClick={pickRole}
              chosen={roleOptions.flatMap(({ value }, i) =>
                chosenRoles.includes(value) ? [i] : [],
              )}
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
                <ToolbarGroup align={{ default: "alignEnd" }}>
                  <ToolbarItem>
                    <Button
                      variant="secondary"
                      icon={<PlusIcon />}
                      onClick={() => setGranting(true)}
                    >
                      Grant access
                    </Button>
                  </ToolbarItem>
                </ToolbarGroup>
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
                <Th sort={th("role")}>Role or permissions</Th>
                <Th sort={th("source")}>Access source</Th>
                <Th screenReaderText="Actions" />
              </Tr>
            </Thead>
            <Tbody>
              {paging.shown.map((g) => {
                const access = permissions.get(g.id);
                if (!access) return null;
                const manage = scope.canAdmin && !g.grantee_team_id && access.canonical === g;
                const canEdit =
                  manage && (!!access.direct || (!access.admin && access.available.length > 0));
                const canRemove = manage && !access.admin && access.effective.length > 0;
                const canDelete =
                  manage && access.direct === g && access.restricted && !access.effective.length;
                return (
                  <Tr key={g.id}>
                    <Td dataLabel="Principal">
                      <Principal g={g} tone={toneIcon} />
                    </Td>
                    <Td dataLabel="Role or permissions">
                      {access.restricted ? (
                        <PermissionLabels permissions={access.effective} />
                      ) : (
                        <GrantRole g={g} />
                      )}
                    </Td>
                    <Td dataLabel="Access source">{source(g)}</Td>
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowActions
                        name={who(g)}
                        edit={canEdit && (() => setEditing(g))}
                        remove={
                          canDelete &&
                          (access.hasInherited
                            ? { disabled: "This restriction blocks inherited access." }
                            : () => setDeleting(g))
                        }
                        more={[
                          scope.canAdmin &&
                            !!g.grantee_team_id &&
                            !g.inherited && {
                              label: "Stop sharing",
                              danger: true,
                              onClick: () => setRemoving(g),
                            },
                          canRemove && {
                            label: "Remove",
                            danger: true,
                            onClick: () => setRemoving(g),
                          },
                        ]}
                      />
                    </Td>
                  </Tr>
                );
              })}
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
      {deleting && (
        <ConfirmModal
          title="Delete assignment?"
          confirm="Delete assignment"
          icon={<TrashIcon />}
          action={() => api.delete(`/grants/${deleting.id}`)}
          onClose={() => setDeleting(null)}
          onDone={refresh}
        >
          <GrantRow
            g={deleting}
            label="Assignment"
            tone={toneIcon}
            permissions={permissions.get(deleting.id)}
          />
          <p>
            This deletes the assignment on {scope.name}. Any other grants can apply once this
            restriction is gone.
          </p>
        </ConfirmModal>
      )}
      {removing && (
        <ConfirmModal
          title={removing.grantee_team_id ? "Stop sharing?" : "Remove permissions?"}
          confirm={removing.grantee_team_id ? "Stop sharing" : "Remove"}
          icon={<TrashIcon />}
          action={() =>
            removing.grantee_team_id
              ? api.delete(`/grants/${removing.id}`)
              : savePermissions(scope, removing, permissions.get(removing.id)?.direct, ["view"])
          }
          onClose={() => setRemoving(null)}
          onDone={refresh}
        >
          <GrantRow
            g={removing}
            label={removing.grantee_team_id ? "Team" : "Assignment"}
            tone={toneIcon}
            permissions={permissions.get(removing.id)}
          />
          <p>
            {removing.grantee_team_id
              ? `The team’s objects will lose access to ${scope.name}.`
              : `This removes all permissions on ${scope.name} and the resources below it.`}
          </p>
        </ConfirmModal>
      )}
      {editing && (
        <EditPermissionsModal
          scope={scope}
          principal={editing}
          grants={all}
          roles={roles}
          assignment={
            <GrantRow
              g={editing}
              label="Assignment"
              tone={toneIcon}
              permissions={permissions.get(editing.id)}
            />
          }
          onClose={() => setEditing(null)}
          onDone={refresh}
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
