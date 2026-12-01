// Administration › Users (docs: design/users-and-permissions.md): every account, for system admins, as a list like
// the others (search, filters, New user at the top); new and edited on a form page of their own (UserFormPage), the
// password among them; enabling and deleting in the row's menu. What they may do comes from roles in the organizations.
import { useContext, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  Alert, Button, Checkbox, EmptyState, EmptyStateBody, Flex, Form, FormGroup, Modal, ModalBody, ModalFooter, ModalHeader,
  PageSection, SearchInput, TextInput, Title, Toolbar, ToolbarContent, ToolbarGroup, ToolbarItem,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import CheckIcon from "@patternfly/react-icons/dist/esm/icons/check-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { api, type User } from "../api";
import { ConfirmModal } from "../components/ConfirmModal";
import { FilterSelect } from "../components/FilterSelect";
import { Helper, Section } from "../components/FormCard";
import { initials } from "../components/GrantAccess";
import { KindTitle } from "../components/KindTitle";
import { RowActions } from "../components/RowActions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { formatTime } from "../components/format";
import { useLoad } from "../components/useLoad";
import { useUrlSearch } from "../components/useUrlSearch";
import { useBreadcrumb } from "../breadcrumb";
import { MeContext } from "../me";
import "./project-form.css";

/** Same rule as the API (schemas.MIN_PASSWORD). */
export const MIN_PASSWORD = 12;

export function passwordProblem(password: string, username: string): string | null {
  if (!password) return null;
  if (password.length < MIN_PASSWORD) return `At least ${MIN_PASSWORD} characters.`;
  if (password.toLowerCase() === username.trim().toLowerCase()) return "Must not be the username.";
  return null;
}

/** A new password typed twice: ready when it's valid and both match (or, where it's optional, both are empty). */
export function passwordReady(password: string, confirm: string, username: string, required: boolean): boolean {
  if (!password && !confirm) return !required;
  return !!password && !passwordProblem(password, username) && password === confirm;
}

/** The new password and its confirmation, side by side: everywhere a password is set. `note` follows the length. */
function NewPasswordFields({ id, label, username, password, confirm, onPassword, onConfirm, required, note }: {
  id: string; label: string; username: string; password: string; confirm: string; onPassword: (v: string) => void;
  onConfirm: (v: string) => void; required: boolean; note: string;
}) {
  const problem = passwordProblem(password, username);
  const mismatch = !!confirm && confirm !== password;
  return (
    <div className="glodrik-form-grid">
      <FormGroup label={label} isRequired={required} fieldId={id}>
        <TextInput id={id} type="password" value={password} onChange={(_e, v) => onPassword(v)} isRequired={required}
          autoComplete="new-password" validated={problem ? "error" : "default"} />
        <Helper variant={problem ? "error" : undefined}>{problem ?? `At least ${MIN_PASSWORD} characters. ${note}`}</Helper>
      </FormGroup>
      <FormGroup label="Confirm password" isRequired={required} fieldId={`${id}-confirm`}>
        <TextInput id={`${id}-confirm`} type="password" value={confirm} onChange={(_e, v) => onConfirm(v)} isRequired={required}
          autoComplete="new-password" validated={mismatch ? "error" : "default"} />
        {mismatch && <Helper variant="error">Doesn't match.</Helper>}
      </FormGroup>
    </div>
  );
}

const ROLE_OPTIONS = [{ value: "admin", label: "System admin" }, { value: "user", label: "User" }];
const SIGN_IN_OPTIONS = [{ value: "password", label: "Password" }, { value: "sso", label: "Single sign-on" }];
const STATE_OPTIONS = [{ value: "active", label: "Active" }, { value: "disabled", label: "Disabled" }];
const none = (text = "–") => <span className="glodrik-muted">{text}</span>;

export function UsersPage() {
  const me = useContext(MeContext);
  const navigate = useNavigate();
  const users = useLoad((s) => api.get<User[]>("/users", s), []);
  const [search, setSearch] = useUrlSearch();
  const [roles, setRoles] = useState<string[]>([]);
  const [signIns, setSignIns] = useState<string[]>([]);
  const [states, setStates] = useState<string[]>([]);
  const [orgs, setOrgs] = useState<string[]>([]);
  const [deleting, setDeleting] = useState<User | null>(null);
  const [error, setError] = useState<string | null>(null);
  const all = useMemo(() => users.data ?? [], [users.data]);
  const orgOptions = useMemo(() => [...new Set(all.flatMap((u) => u.organizations ?? []))].sort()
    .map((o) => ({ value: o, label: o })), [all]);
  const q = search.trim().toLowerCase();
  const shown = all.filter((u) => (!q || [u.username, u.name, u.email].some((v) => v.toLowerCase().includes(q)))
    && (!roles.length || roles.includes(u.is_admin ? "admin" : "user"))
    && (!signIns.length || signIns.includes(u.sso ? "sso" : "password"))
    && (!states.length || states.includes(u.disabled ? "disabled" : "active"))
    && (!orgs.length || (u.organizations ?? []).some((o) => orgs.includes(o))));
  const paging = usePaging(shown, JSON.stringify([q, roles, signIns, states, orgs]));
  const filtered = !!(q || roles.length || signIns.length || states.length || orgs.length);
  const clearFilters = () => { setSearch(""); setRoles([]); setSignIns([]); setStates([]); setOrgs([]); };

  async function setDisabled(user: User, disabled: boolean) {
    setError(null);
    try {
      await api.patch(`/users/${user.id}`, { disabled });
      users.reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}>
          <div>
            <Title headingLevel="h1">Users</Title>
            <p className="glodrik-muted">Everyone who can sign in. What they may do comes from their roles in the organizations.</p>
          </div>
          <Button icon={<PlusIcon />} onClick={() => navigate("/users/new")}>New user</Button>
        </Flex>
      </PageSection>
      <PageSection isFilled>
        {(users.error || error) && <Alert variant="danger" isInline title={users.error ?? error} className="pf-v6-u-mb-md" />}
        <div className="glodrik-panel">
          <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
            <ToolbarContent>
              <ToolbarItem>
                <SearchInput aria-label="Find a user" placeholder="Find a user…" value={search}
                  onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} style={{ minWidth: "18rem" }} />
              </ToolbarItem>
              <ToolbarGroup variant="filter-group">
                <FilterSelect category="Role" options={ROLE_OPTIONS} chosen={roles} onChange={setRoles} />
                <FilterSelect category="Sign-in" options={SIGN_IN_OPTIONS} chosen={signIns} onChange={setSignIns} />
                <FilterSelect category="State" options={STATE_OPTIONS} chosen={states} onChange={setStates} />
                {orgOptions.length > 1 && <FilterSelect category="Organization" options={orgOptions} chosen={orgs} onChange={setOrgs} />}
              </ToolbarGroup>
            </ToolbarContent>
          </Toolbar>
          <Table aria-label="Users" variant="compact" className="glodrik-members">
            <Thead>
              <Tr><Th>User</Th><Th>Email</Th><Th>Role</Th><Th>Sign-in</Th><Th modifier="nowrap">Organizations</Th>
                <Th modifier="nowrap">Last sign-in</Th><Th screenReaderText="Actions" /></Tr>
            </Thead>
            <Tbody>
              {paging.shown.map((u) => {
                const self = u.id === me?.id;
                return (
                  <Tr key={u.id}>
                    <Td dataLabel="User">
                      <div className="glodrik-row-identity">
                        <span className="glodrik-avatar" aria-hidden>{initials(u.name || u.username)}</span>
                        <div>
                          <div>
                            <Link to={`/users/${u.id}/edit`} className="glodrik-name-link">{u.name || u.username}</Link>
                            {self && <> <span className="glodrik-tag">You</span></>}
                            {u.disabled && <> <span className="glodrik-tag">Disabled</span></>}
                          </div>
                          {u.name && u.name !== u.username && <div className="glodrik-muted">{u.username}</div>}
                        </div>
                      </div>
                    </Td>
                    <Td dataLabel="Email" className="glodrik-break">{u.email || none()}</Td>
                    <Td dataLabel="Role">{u.is_admin ? <span className="glodrik-role">System admin</span> : "User"}</Td>
                    <Td dataLabel="Sign-in" modifier="nowrap">{u.sso ? "Single sign-on" : "Password"}</Td>
                    <Td dataLabel="Organizations">
                      {u.organizations?.length
                        ? <span className="glodrik-tags">{u.organizations.map((o) => <span key={o} className="glodrik-tag">{o}</span>)}</span>
                        : none("None")}
                    </Td>
                    <Td dataLabel="Last sign-in" modifier="nowrap">{u.last_login_at ? formatTime(u.last_login_at) : none("Never")}</Td>
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowActions name={u.username} edit={`/users/${u.id}/edit`}
                        remove={self ? { disabled: "You can't delete yourself" } : () => setDeleting(u)}
                        more={[
                          u.disabled
                            ? { label: "Enable", onClick: () => void setDisabled(u, false) }
                            : { label: "Disable", warning: true, onClick: () => void setDisabled(u, true), disabled: self && "You can't disable yourself" },
                        ]} />
                    </Td>
                  </Tr>
                );
              })}
            </Tbody>
          </Table>
          {users.data && !shown.length && (
            <EmptyState titleText="No user matches" headingLevel="h2" variant="sm">
              {filtered && <EmptyStateBody><Button variant="link" isInline onClick={clearFilters}>Clear the filters</Button></EmptyStateBody>}
            </EmptyState>
          )}
        </div>
        {all.length > 0 && <TableFooter {...paging.footer} />}
      </PageSection>
      {deleting && (
        <ConfirmModal title="Delete user?" confirm="Delete user" icon={<TrashIcon />}
          action={() => api.delete(`/users/${deleting.id}`)} onClose={() => setDeleting(null)}
          onDone={() => { setDeleting(null); users.reload(); }}>
          <UserItem user={deleting} />
          <p>They're signed out. Jobs they launched keep their username. To keep the account, disable it instead.</p>
        </ConfirmModal>
      )}
    </>
  );
}

/** The user a dialog is about, as its bordered list. */
function UserItem({ user }: { user: User }) {
  return (
    <ul className="glodrik-panel glodrik-dialog-list" aria-label="User">
      <li><span className="glodrik-avatar" aria-hidden>{initials(user.name || user.username)}</span>
        <span className="glodrik-break"><span className="glodrik-strong">{user.name || user.username}</span>
          <span className="glodrik-muted"> · {user.username}</span></span></li>
    </ul>
  );
}

/** A user, new (/users/new) or edited (/users/{id}/edit), on the form page blueprint. */
export function UserFormPage() {
  const { id } = useParams();
  const user = useLoad((s) => (id ? api.get<User>(`/users/${id}`, s) : Promise.resolve(undefined)), [id]);
  if (id && !user.data) {
    return <PageSection>{user.error ? <Alert variant="danger" isInline title={user.error} /> : <span className="glodrik-muted">Loading…</span>}</PageSection>;
  }
  return <UserForm key={user.data?.id ?? "new"} user={user.data} />;
}

function UserForm({ user }: { user?: User }) {
  const me = useContext(MeContext);
  const navigate = useNavigate();
  const self = user?.id === me?.id;
  const [username, setUsername] = useState("");
  const [name, setName] = useState(user?.name ?? "");
  const [email, setEmail] = useState(user?.email ?? "");
  const [isAdmin, setIsAdmin] = useState(user?.is_admin ?? false);
  // Editing, a password typed here replaces theirs (single sign-on users have none in Glodrik).
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const ready = (!!user || !!username.trim()) && passwordReady(password, confirm, user?.username ?? username, !user);
  const back = user ? `/users?q=${encodeURIComponent(user.username)}` : "/users";
  useBreadcrumb(user ? [{ label: user.username, to: back }, { label: "Edit" }] : [{ label: "New user" }]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!ready || busy) return;
    setBusy(true);
    setError(null);
    try {
      const saved = user
        ? await api.patch<User>(`/users/${user.id}`, { name, email, is_admin: isAdmin, ...(password ? { password } : {}) })
        : await api.post<User>("/users", { username: username.trim(), name, email, is_admin: isAdmin, password });
      navigate(`/users?q=${encodeURIComponent(saved.username)}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          <KindTitle kind="user">{user ? "Edit user" : "New user"}</KindTitle>
          <span className="glodrik-muted"><span className="glodrik-required">*</span> Required</span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="user-form" onSubmit={submit} className="glodrik-form-main glodrik-form-narrow">
          {error && <Alert variant="danger" isInline title={error} />}
          {user?.sso && (
            <Alert variant="info" isInline title="Signs in through single sign-on: the provider sets the name and email at every
              sign-in, and the system admin role too where admin groups are set up." />
          )}
          <Section title="Account">
            <div className="glodrik-form-grid">
              <FormGroup label="Username" isRequired={!user} fieldId="u-username" className="glodrik-form-wide">
                <TextInput id="u-username" value={user ? user.username : username} onChange={(_e, v) => setUsername(v)}
                  isRequired={!user} isDisabled={!!user} autoFocus={!user} maxLength={63} autoCapitalize="none"
                  spellCheck={false} autoComplete="off" />
                {!user && <Helper>Lowercase letters, digits, ".", "_", "-" and "@". Can't be changed later.</Helper>}
              </FormGroup>
              <FormGroup label="Name" fieldId="u-name">
                <TextInput id="u-name" value={name} onChange={(_e, v) => setName(v)} maxLength={127} autoFocus={!!user} />
              </FormGroup>
              <FormGroup label="Email" fieldId="u-email">
                <TextInput id="u-email" type="email" value={email} onChange={(_e, v) => setEmail(v)} maxLength={254} />
              </FormGroup>
            </div>
          </Section>
          {!user?.sso && (
            <Section title="Password">
              <NewPasswordFields id="u-password" label={user ? "New password" : "Password"} username={user?.username ?? username}
                password={password} confirm={confirm} onPassword={setPassword} onConfirm={setConfirm} required={!user}
                note={user ? "Signs them out everywhere." : "Give it to the user; they can change it."} />
            </Section>
          )}
          <Section title="Role">
            <Checkbox id="u-admin" label="System admin" isChecked={isAdmin} onChange={(_e, v) => setIsAdmin(v)} isDisabled={self}
              description={self ? "You can't take this from yourself." : "Does everything in every organization and manages users."} />
          </Section>
          <div className="glodrik-form-actions">
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>Cancel</Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !ready}>{user ? "Save changes" : "Create user"}</Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}

/** A dialog's form: its error, busy state and submit. */
function useSubmit(onDone: () => void) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  return { error, busy, submit };
}

/** Changing your own password: needs the current one; your other sessions end. */
export function ChangePasswordModal({ onClose }: { onClose: () => void }) {
  const me = useContext(MeContext);
  const [current, setCurrent] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [done, setDone] = useState(false);
  const { error, busy, submit } = useSubmit(() => setDone(true));
  return (
    <Modal isOpen onClose={busy ? undefined : onClose} variant="small" aria-labelledby="change-password-title">
      <ModalHeader title="Change password" labelId="change-password-title" />
      <ModalBody className="glodrik-dialog-body">
        {done ? (
          <Alert variant="success" isInline isPlain title="Your password was changed." />
        ) : (
          <Form id="change-password-form" onSubmit={(e) => {
            e.preventDefault();
            void submit(() => api.put("/me/password", { current_password: current, new_password: password }));
          }}>
            {error && <Alert variant="danger" isInline title={error.replace(/^current_password: /, "Current password: ")} />}
            <input type="text" autoComplete="username" value={me?.username ?? ""} hidden readOnly />
            <FormGroup label="Current password" isRequired fieldId="current-password">
              <TextInput id="current-password" type="password" value={current} onChange={(_e, v) => setCurrent(v)}
                isRequired autoFocus autoComplete="current-password" />
            </FormGroup>
            <NewPasswordFields id="new-password" label="New password" username={me?.username ?? ""} password={password}
              confirm={confirm} onPassword={setPassword} onConfirm={setConfirm} required
              note="Signs you out in other browsers and tabs." />
          </Form>
        )}
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        {done ? <Button onClick={onClose}>Close</Button> : (
          <>
            <Button variant="secondary" onClick={onClose} isDisabled={busy}>Cancel</Button>
            <Button type="submit" form="change-password-form" icon={<CheckIcon />} isLoading={busy}
              isDisabled={busy || !current || !passwordReady(password, confirm, me?.username ?? "", true)}>Change password</Button>
          </>
        )}
      </ModalFooter>
    </Modal>
  );
}
