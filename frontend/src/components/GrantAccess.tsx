import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { Alert, Button, MenuToggle, SearchInput, Select, SelectList, SelectOption, Title } from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import InfoCircleIcon from "@patternfly/react-icons/dist/esm/icons/info-circle-icon";
import ShieldIcon from "@patternfly/react-icons/dist/esm/icons/shield-alt-icon";
import TimesIcon from "@patternfly/react-icons/dist/esm/icons/times-icon";
import UserIcon from "@patternfly/react-icons/dist/esm/icons/user-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import { api, type Grant, type Role, type UserGroup } from "../api";
import { ROLE_LABELS, shareable, type Scope } from "./Access";
import { useOwners } from "../owners";
import { useLoad } from "./useLoad";
import { useBreadcrumbTail } from "../breadcrumb";

interface UserBrief { id: string; username: string; name: string }
type Group = UserGroup & { member_count?: number | null };
interface Chosen<T> { item: T; role: Role }

export const initials = (name: string) =>
  name.split(/[\s._-]+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("");

/** A search field with a list of matches below it; choosing one (or Add) takes it. */
function Picker<T>({ label, placeholder, search, keyOf, render, onPick }: {
  label: string; placeholder: string; search: (q: string, signal: AbortSignal) => Promise<T[]>;
  keyOf: (t: T) => string; render: (t: T) => React.ReactNode; onPick: (t: T) => void;
}) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [found, setFound] = useState<T[]>([]);
  const [active, setActive] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const ctl = new AbortController();
    const t = setTimeout(() => {
      search(q.trim(), ctl.signal).then((r) => { setFound(r); setActive(0); setError(null); },
        (e) => { if (!ctl.signal.aborted) setError(e instanceof Error ? e.message : String(e)); });
    }, q ? 200 : 0);
    return () => { clearTimeout(t); ctl.abort(); };
  }, [q, search]);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  function pick(t: T | undefined) {
    if (!t) return;
    onPick(t);
    setQ("");
    setOpen(false);
  }
  const listId = `${label.replace(/\W+/g, "-").toLowerCase()}-matches`;
  return (
    <div className="glodrik-picker" ref={box}>
      <div className="glodrik-picker-row">
        <SearchInput aria-label={label} placeholder={placeholder} value={q} aria-controls={listId}
          onChange={(_e, v) => { setQ(v); setOpen(true); }} onClear={() => { setQ(""); setOpen(false); }}
          onFocus={() => setOpen(true)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") { e.preventDefault(); setOpen(true); setActive((a) => Math.min(a + 1, found.length - 1)); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
            else if (e.key === "Enter") { e.preventDefault(); pick(found[active]); }
            else if (e.key === "Escape") setOpen(false);
          }} />
        <Button variant="secondary" isDisabled={!q.trim() || !found.length} onClick={() => pick(found[active])}>Add</Button>
      </div>
      {open && (found.length > 0 || (q.trim() && !error)) && (
        <ul className="glodrik-picker-menu" id={listId} role="listbox" aria-label="Matches">
          {found.map((t, i) => (
            <li key={keyOf(t)} role="option" aria-selected={i === active}>
              <button type="button" className={i === active ? "glodrik-picker-active" : undefined}
                onMouseEnter={() => setActive(i)} onClick={() => pick(t)}>{render(t)}</button>
            </li>
          ))}
          {!found.length && <li className="glodrik-muted glodrik-picker-none">No match</li>}
        </ul>
      )}
      {error && <Alert variant="danger" isInline isPlain title={error} />}
    </div>
  );
}

/** A role menu: each role with what it allows on the type below it. */
function RoleSelect({ id, roles, value, onChange, label }: {
  id: string; roles: { role: Role; help: string }[]; value: Role; onChange: (r: Role) => void; label: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Select id={id} isOpen={open} onOpenChange={setOpen} selected={value} popperProps={{ maxWidth: "24rem" }}
      onSelect={(_e, v) => { onChange(v as Role); setOpen(false); }}
      toggle={(ref) => (
        <MenuToggle ref={ref} aria-label={label} isExpanded={open} onClick={() => setOpen((o) => !o)}
          className="glodrik-role-select">{ROLE_LABELS[value]}</MenuToggle>
      )}>
      <SelectList aria-label={label}>
        {roles.map((r) => <SelectOption key={r.role} value={r.role} description={r.help || undefined}>{ROLE_LABELS[r.role]}</SelectOption>)}
      </SelectList>
    </Select>
  );
}

/**
 * Grant roles to several users and groups at once (POST /grants/batch: all or none). Only principals
 * without a direct role on the scope are offered; theirs are changed in the list.
 */
export function GrantAccessView({ scope, roles, grants, organizationName, onBack, onDone }: {
  scope: Scope; roles: { role: Role; help: string }[]; grants: Grant[]; organizationName?: string;
  onBack: () => void; onDone: () => void;
}) {
  useBreadcrumbTail("Grant access", onBack);
  const first = roles[0]!.role;
  const [users, setUsers] = useState<Chosen<UserBrief>[]>([]);
  const [groups, setGroups] = useState<Chosen<Group>[]>([]);
  // Sharing with teams (a team's credential, gateway, inventory, project or environment): they get use.
  const owners = useOwners();
  const canShare = shareable(scope);
  const [teams, setTeams] = useState<{ id: string; name: string }[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const allGroups = useLoad((s) => api.get<Group[]>(`/groups?organization=${scope.organizationId}`, s), [scope.organizationId]);
  const direct = grants.filter((g) => !g.inherited);
  const hasRole = (id: string) => direct.some((g) => g.user_id === id || g.group_id === id || g.grantee_team_id === id);
  const label = scope.type === "project" ? "project" : scope.type;

  // Stable between renders, so the pickers search again only when these change.
  const searchUsers = useCallback(async (q: string, signal: AbortSignal) => {
    const found = await api.get<UserBrief[]>(`/grants/candidates?scope_type=${scope.type}&scope_id=${scope.id}&q=${encodeURIComponent(q)}`, signal);
    return found.filter((u) => !hasRole(u.id) && !users.some((p) => p.item.id === u.id));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope.type, scope.id, grants, users]);
  const searchGroups = useCallback(async (q: string) => {
    const s = q.toLowerCase();
    return (allGroups.data ?? []).filter((g) => (!s || g.name.toLowerCase().includes(s)) && !hasRole(g.id)
      && !groups.some((p) => p.item.id === g.id)).slice(0, 10);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [allGroups.data, grants, groups]);

  const searchTeams = useCallback(async (q: string) => {
    const s = q.toLowerCase();
    return owners.teams.filter((t) => t.organization_id === scope.organizationId && t.id !== scope.ownerTeam
      && !hasRole(t.id) && !teams.some((x) => x.id === t.id) && (!s || t.name.toLowerCase().includes(s)))
      .map((t) => ({ id: t.id, name: owners.teamLabel(t.id) })).slice(0, 10);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [owners, grants, teams, scope.organizationId, scope.ownerTeam]);
  const count = users.length + groups.length + teams.length;
  async function grant() {
    setBusy(true);
    setError(null);
    try {
      await api.post("/grants/batch", {
        scope_type: scope.type, scope_id: scope.id,
        grants: [...users.map((u) => ({ user_id: u.item.id, role: u.role })), ...groups.map((g) => ({ group_id: g.item.id, role: g.role })),
          ...teams.map((t) => ({ grantee_team_id: t.id, role: "use" }))],
      });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }
  const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

  return (
    <>
      <div className="glodrik-permissions">
        <div>
          <Title headingLevel="h2" size="2xl">Grant access</Title>
          <p className="glodrik-muted">Add users and groups and choose their {label} roles.</p>
        </div>
        <div className="glodrik-panel glodrik-permissions-banner">
          <ShieldIcon />
          <span>Organization admins already have access through {organizationName ?? "the organization"}, and system admins everywhere.</span>
          <Link to="/organization">View organization</Link>
        </div>
        {error && <Alert variant="danger" isInline title={error} />}
        <section className="glodrik-panel glodrik-grant-card" aria-label="New assignments">
          <Title headingLevel="h3" size="xl">New assignments</Title>

          <div className="glodrik-grant-section">
            <Title headingLevel="h4" size="lg" className="glodrik-grant-section-title">
              <UserIcon /> Users <span className="glodrik-count-chip">{users.length}</span>
            </Title>
            <Picker<UserBrief> label="Find a user" placeholder="Search users by name or username…" search={searchUsers}
              keyOf={(u) => u.id}
              render={(u) => <><span className="glodrik-avatar" aria-hidden>{initials(u.name || u.username)}</span>
                <span><span className="glodrik-strong">{u.name || u.username}</span>
                  {u.name && <span className="glodrik-muted"> · {u.username}</span>}</span></>}
              onPick={(u) => setUsers((l) => [...l, { item: u, role: first }])} />
            {users.length > 0 && (
              <Table aria-label="Users to add" variant="compact" className="glodrik-grant-table">
                <Thead><Tr><Th>User</Th><Th width={30}>{scope.type === "project" ? "Project role" : "Role"}</Th><Th modifier="fitContent">Remove</Th></Tr></Thead>
                <Tbody>
                  {users.map((u, i) => (
                    <Tr key={u.item.id}>
                      <Td dataLabel="User">
                        <span className="glodrik-grant-who">
                          <span className="glodrik-avatar" aria-hidden>{initials(u.item.name || u.item.username)}</span>
                          <span><span className="glodrik-strong">{u.item.name || u.item.username}</span>
                            {u.item.name && <span className="glodrik-muted glodrik-small glodrik-block">{u.item.username}</span>}</span>
                        </span>
                      </Td>
                      <Td dataLabel="Role">
                        <RoleSelect id={`grant-user-${i}`} roles={roles} value={u.role} label={`Role of ${u.item.username}`}
                          onChange={(r) => setUsers((l) => l.map((x) => (x === u ? { ...x, role: r } : x)))} />
                      </Td>
                      <Td dataLabel="Remove" className="glodrik-row-action">
                        <Button variant="plain" aria-label={`Remove ${u.item.username}`} icon={<TimesIcon />}
                          onClick={() => setUsers((l) => l.filter((x) => x !== u))} />
                      </Td>
                    </Tr>
                  ))}
                </Tbody>
              </Table>
            )}
          </div>

          <div className="glodrik-grant-section">
            <Title headingLevel="h4" size="lg" className="glodrik-grant-section-title">
              <UsersIcon /> Groups <span className="glodrik-count-chip">{groups.length}</span>
            </Title>
            <Picker<Group> label="Find a group" placeholder="Search groups…" search={searchGroups} keyOf={(g) => g.id}
              render={(g) => <><span className="glodrik-principal-icon" aria-hidden><UsersIcon /></span>
                <span><span className="glodrik-strong">{g.name}</span>
                  {g.member_count != null && <span className="glodrik-muted"> · {plural(g.member_count, "member")}</span>}</span></>}
              onPick={(g) => setGroups((l) => [...l, { item: g, role: first }])} />
            {allGroups.error && <Alert variant="danger" isInline isPlain title={allGroups.error} />}
            {groups.length > 0 && (
              <Table aria-label="Groups to add" variant="compact" className="glodrik-grant-table">
                <Thead><Tr><Th>Group</Th><Th width={30}>{scope.type === "project" ? "Project role" : "Role"}</Th><Th modifier="fitContent">Remove</Th></Tr></Thead>
                <Tbody>
                  {groups.map((g, i) => (
                    <Tr key={g.item.id}>
                      <Td dataLabel="Group">
                        <span className="glodrik-grant-who">
                          <span className="glodrik-principal-icon glodrik-group-icon" aria-hidden><UsersIcon /></span>
                          <span><span className="glodrik-strong">{g.item.name}</span>
                            {g.item.member_count != null && (
                              <span className="glodrik-muted glodrik-small glodrik-block">{plural(g.item.member_count, "member")}</span>
                            )}</span>
                        </span>
                      </Td>
                      <Td dataLabel="Role">
                        <RoleSelect id={`grant-group-${i}`} roles={roles} value={g.role} label={`Role of ${g.item.name}`}
                          onChange={(r) => setGroups((l) => l.map((x) => (x === g ? { ...x, role: r } : x)))} />
                      </Td>
                      <Td dataLabel="Remove" className="glodrik-row-action">
                        <Button variant="plain" aria-label={`Remove ${g.item.name}`} icon={<TimesIcon />}
                          onClick={() => setGroups((l) => l.filter((x) => x !== g))} />
                      </Td>
                    </Tr>
                  ))}
                </Tbody>
              </Table>
            )}
          </div>

          {canShare && (
            <div className="glodrik-grant-section">
              <Title headingLevel="h4" size="lg" className="glodrik-grant-section-title">
                <UsersIcon /> Teams <span className="glodrik-count-chip">{teams.length}</span>
              </Title>
              <Picker<{ id: string; name: string }> label="Find a team" placeholder="Search teams…" search={searchTeams}
                keyOf={(t) => t.id}
                render={(t) => <><span className="glodrik-principal-icon" aria-hidden><UsersIcon /></span>
                  <span className="glodrik-strong">{t.name}</span></>}
                onPick={(t) => setTeams((l) => [...l, t])} />
              {teams.length > 0 && (
                <Table aria-label="Teams to share with" variant="compact" className="glodrik-grant-table">
                  <Thead><Tr><Th>Team</Th><Th width={30}>Role</Th><Th modifier="fitContent">Remove</Th></Tr></Thead>
                  <Tbody>
                    {teams.map((t) => (
                      <Tr key={t.id}>
                        <Td dataLabel="Team">
                          <span className="glodrik-grant-who">
                            <span className="glodrik-principal-icon glodrik-group-icon" aria-hidden><UsersIcon /></span>
                            <span><span className="glodrik-strong">{t.name}</span>
                              <span className="glodrik-muted glodrik-small glodrik-block">its objects may use it</span></span>
                          </span>
                        </Td>
                        <Td dataLabel="Role"><span className="glodrik-role">{ROLE_LABELS.use}</span></Td>
                        <Td dataLabel="Remove" className="glodrik-row-action">
                          <Button variant="plain" aria-label={`Remove ${t.name}`} icon={<TimesIcon />}
                            onClick={() => setTeams((l) => l.filter((x) => x !== t))} />
                        </Td>
                      </Tr>
                    ))}
                  </Tbody>
                </Table>
              )}
            </div>
          )}

          <p className="glodrik-muted glodrik-small glodrik-grant-note">
            <InfoCircleIcon /> Only new, direct {label} assignments are added; change existing ones in the access list. Group roles apply
            to all current and future members.
          </p>
        </section>
        <p className="glodrik-grant-summary">
          {plural(count, "new assignment")}
          {count > 0 && <span className="glodrik-muted"> · {plural(users.length, "user")} · {plural(groups.length, "group")}
            {canShare && <> · {plural(teams.length, "team")}</>}</span>}
        </p>
      </div>
      <div className="glodrik-form-footer">
        <Button variant="secondary" onClick={onBack} isDisabled={busy}>Cancel</Button>
        <Button onClick={() => void grant()} isLoading={busy} isDisabled={busy || !count}>Grant access</Button>
      </div>
    </>
  );
}
