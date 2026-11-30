import { useCallback, useEffect, useRef, useState } from "react";
import {
  Alert, Button, MenuToggle, Modal, ModalBody, ModalFooter, ModalHeader, SearchInput, Select, SelectList, SelectOption, Title,
} from "@patternfly/react-core";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TimesIcon from "@patternfly/react-icons/dist/esm/icons/times-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import { api, type Grant, type Role, type UserGroup } from "../api";
import { ROLE_LABELS, shareable, type Scope } from "./Access";
import { useOwners } from "../owners";
import { useLoad } from "./useLoad";
import { FieldHelp } from "./FormCard";
import { scopeTone, toneClass } from "../kindIcons";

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
 * Grant roles to several users and groups at once, and share with teams (POST /grants/batch: all or none), in a
 * dialog after the blueprint (SyncAllModal): a part per kind, the chosen as a bordered list. Only principals
 * without a direct role on the scope are offered; theirs are changed in the list.
 */
export function GrantAccessModal({ scope, roles, grants, onClose, onDone }: {
  scope: Scope; roles: { role: Role; help: string }[]; grants: Grant[];
  onClose: () => void; onDone: () => void;
}) {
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
  const tone = toneClass(scopeTone(scope.type));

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
  const remove = (name: string, onClick: () => void) => (
    <Button variant="plain" aria-label={`Remove ${name}`} icon={<TimesIcon />} onClick={onClick} />
  );

  return (
    <Modal variant="medium" isOpen onClose={busy ? undefined : onClose} aria-labelledby="grant-title">
      <ModalHeader title="Grant access" labelId="grant-title" />
      <ModalBody className="glodrik-dialog-body glodrik-grant">
      {error && <Alert variant="danger" isInline title={error} />}
      <Part title="Users" count={users.length} help={<>Only users without a direct {label} role are offered; change
        existing ones in the access list.</>}>
        <Picker<UserBrief> label="Find a user" placeholder="Search users by name or username…" search={searchUsers}
          keyOf={(u) => u.id}
          render={(u) => <><span className="glodrik-avatar" aria-hidden>{initials(u.name || u.username)}</span>
            <span><span className="glodrik-strong">{u.name || u.username}</span>
              {u.name && <span className="glodrik-muted"> · {u.username}</span>}</span></>}
          onPick={(u) => setUsers((l) => [...l, { item: u, role: first }])} />
        {users.length > 0 && (
          <ul className="glodrik-panel glodrik-dialog-list glodrik-grant-list" aria-label="Users to add">
            {users.map((u, i) => (
              <li key={u.item.id}>
                <span className="glodrik-avatar" aria-hidden>{initials(u.item.name || u.item.username)}</span>
                <span className="glodrik-break"><span className="glodrik-strong">{u.item.name || u.item.username}</span>
                  {u.item.name && <span className="glodrik-muted"> · {u.item.username}</span>}</span>
                <RoleSelect id={`grant-user-${i}`} roles={roles} value={u.role} label={`Role of ${u.item.username}`}
                  onChange={(r) => setUsers((l) => l.map((x) => (x === u ? { ...x, role: r } : x)))} />
                {remove(u.item.username, () => setUsers((l) => l.filter((x) => x !== u)))}
              </li>
            ))}
          </ul>
        )}
      </Part>

      <Part title="Groups" count={groups.length} help="A group's role applies to all its members, current and future.">
        <Picker<Group> label="Find a group" placeholder="Search groups…" search={searchGroups} keyOf={(g) => g.id}
          render={(g) => <><span className={`glodrik-principal-icon ${tone}`} aria-hidden><UsersIcon /></span>
            <span><span className="glodrik-strong">{g.name}</span>
              {g.member_count != null && <span className="glodrik-muted"> · {plural(g.member_count, "member")}</span>}</span></>}
          onPick={(g) => setGroups((l) => [...l, { item: g, role: first }])} />
        {allGroups.error && <Alert variant="danger" isInline isPlain title={allGroups.error} />}
        {groups.length > 0 && (
          <ul className="glodrik-panel glodrik-dialog-list glodrik-grant-list" aria-label="Groups to add">
            {groups.map((g, i) => (
              <li key={g.item.id}>
                <span className={`glodrik-principal-icon glodrik-group-icon ${tone}`} aria-hidden><UsersIcon /></span>
                <span className="glodrik-break"><span className="glodrik-strong">{g.item.name}</span>
                  {g.item.member_count != null && <span className="glodrik-muted"> · {plural(g.item.member_count, "member")}</span>}</span>
                <RoleSelect id={`grant-group-${i}`} roles={roles} value={g.role} label={`Role of ${g.item.name}`}
                  onChange={(r) => setGroups((l) => l.map((x) => (x === g ? { ...x, role: r } : x)))} />
                {remove(g.item.name, () => setGroups((l) => l.filter((x) => x !== g)))}
              </li>
            ))}
          </ul>
        )}
      </Part>

      {canShare && (
        <Part title="Teams" count={teams.length} help={<>Shared with a team, its objects may use this {label}; teams
          always get the Use role.</>}>
          <Picker<{ id: string; name: string }> label="Find a team" placeholder="Search teams…" search={searchTeams}
            keyOf={(t) => t.id}
            render={(t) => <><span className={`glodrik-principal-icon ${tone}`} aria-hidden><UsersIcon /></span>
              <span className="glodrik-strong">{t.name}</span></>}
            onPick={(t) => setTeams((l) => [...l, t])} />
          {teams.length > 0 && (
            <ul className="glodrik-panel glodrik-dialog-list glodrik-grant-list" aria-label="Teams to share with">
              {teams.map((t) => (
                <li key={t.id}>
                  <span className={`glodrik-principal-icon glodrik-group-icon ${tone}`} aria-hidden><UsersIcon /></span>
                  <span className="glodrik-strong glodrik-break">{t.name}</span>
                  <span className="glodrik-role">{ROLE_LABELS.use}</span>
                  {remove(t.name, () => setTeams((l) => l.filter((x) => x !== t)))}
                </li>
              ))}
            </ul>
          )}
        </Part>
      )}

      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <span className="glodrik-muted glodrik-grant-summary">{plural(count, "new assignment")}</span>
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>Cancel</Button>
        <Button icon={<PlusIcon />} onClick={() => void grant()} isLoading={busy} isDisabled={busy || !count}>Grant access</Button>
      </ModalFooter>
    </Modal>
  );
}

/** A part of the dialog: its title with how many are chosen and its help, then the picker and the chosen. */
function Part({ title, count, help, children }: { title: string; count: number; help: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="glodrik-grant-part" aria-label={title}>
      <Title headingLevel="h3" size="md" className="glodrik-form-card-title">
        {title}<span className="glodrik-count-chip">{count}</span><FieldHelp label={title}>{help}</FieldHelp>
      </Title>
      {children}
    </section>
  );
}
