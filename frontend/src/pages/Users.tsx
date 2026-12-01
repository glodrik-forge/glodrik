import { useContext, useState } from "react";
import {
  Alert, Button, Checkbox, Content, Form, FormGroup, FormHelperText, HelperText, HelperTextItem, Label, Modal,
  ModalBody, ModalFooter, ModalHeader, PageSection, TextInput, Title, Toolbar, ToolbarContent, ToolbarItem,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { RowActions } from "../components/RowActions";
import { api, type User } from "../api";
import { useLoad } from "../components/useLoad";
import { TableFooter, usePaging } from "../components/TableFooter";
import { formatTime } from "../components/format";
import { MeContext } from "../me";

/** Same rule as the API (schemas.MIN_PASSWORD). */
export const MIN_PASSWORD = 12;

export function passwordProblem(password: string, username: string): string | null {
  if (!password) return null;
  if (password.length < MIN_PASSWORD) return `At least ${MIN_PASSWORD} characters.`;
  if (password.toLowerCase() === username.trim().toLowerCase()) return "Must not be the username.";
  return null;
}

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

type Dialog =
  | { kind: "create" } | { kind: "edit"; user: User } | { kind: "password"; user: User } | { kind: "delete"; user: User };

export function UsersPage() {
  const me = useContext(MeContext);
  const users = useLoad((s) => api.get<User[]>("/users", s), []);
  const paging = usePaging(users.data ?? []);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [error, setError] = useState<string | null>(null);
  const close = () => setDialog(null);

  async function setDisabled(user: User, disabled: boolean) {
    setError(null);
    try {
      await api.patch(`/users/${user.id}`, { disabled });
      users.reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  function actions(user: User) {
    const self = user.id === me?.id;
    return (
      <RowActions name={user.username} edit={() => setDialog({ kind: "edit", user })}
        remove={self ? { disabled: "You can't delete yourself" } : () => setDialog({ kind: "delete", user })}
        more={[
          // Single sign-on users have no password in Glodrik (the API refuses one).
          !user.sso && { label: "Set password", onClick: () => setDialog({ kind: "password", user }) },
          user.disabled
            ? { label: "Enable", onClick: () => void setDisabled(user, false) }
            : { label: "Disable", onClick: () => void setDisabled(user, true), disabled: self && "You can't disable yourself" },
        ]} />
    );
  }

  return (
    <>
      <PageSection>
        <Title headingLevel="h1">Users</Title>
        <Content component="p" className="glodrik-muted">
          System admins can do everything in every organization and manage users. Everyone else gets access
          through grants on organizations, teams, folders and objects.
        </Content>
      </PageSection>
      <PageSection isFilled>
        {(users.error || error) && <Alert variant="danger" isInline title={users.error ?? error} />}
        <div className="glodrik-panel">
          <Toolbar>
            <ToolbarContent>
              <ToolbarItem>
                <Button onClick={() => setDialog({ kind: "create" })}>New user</Button>
              </ToolbarItem>
            </ToolbarContent>
          </Toolbar>
          <Table aria-label="Users" variant="compact">
            <Thead>
              <Tr><Th>Username</Th><Th>Name</Th><Th>Email</Th><Th>Role</Th><Th modifier="nowrap">Organizations</Th><Th modifier="nowrap">Last sign-in</Th><Th screenReaderText="Actions" /></Tr>
            </Thead>
            <Tbody>
              {paging.shown.map((u) => (
                <Tr key={u.id}>
                  <Td dataLabel="Username">
                    {u.username}{u.id === me?.id && <span className="glodrik-muted"> (you)</span>}
                    {u.sso && <> <Label isCompact color="teal">SSO</Label></>}
                    {u.disabled && <> <Label isCompact color="grey">Disabled</Label></>}
                  </Td>
                  <Td dataLabel="Name">{u.name}</Td>
                  <Td dataLabel="Email">{u.email}</Td>
                  <Td dataLabel="Role">{u.is_admin ? <Label isCompact color="blue">System admin</Label> : "User"}</Td>
                  <Td dataLabel="Organizations">
                    {u.organizations?.length
                      ? <span className="glodrik-tags">{u.organizations.map((o) => <span key={o} className="glodrik-tag">{o}</span>)}</span>
                      : <span className="glodrik-muted">None</span>}
                  </Td>
                  <Td dataLabel="Last sign-in">{u.last_login_at ? formatTime(u.last_login_at) : "never"}</Td>
                  <Td dataLabel="Actions" isActionCell className="glodrik-row-action">{actions(u)}</Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        </div>
        {users.data && <TableFooter {...paging.footer} />}
      </PageSection>
      {dialog?.kind === "create" && <UserModal onClose={close} onDone={users.reload} />}
      {dialog?.kind === "edit" && <UserModal user={dialog.user} self={dialog.user.id === me?.id} onClose={close} onDone={users.reload} />}
      {dialog?.kind === "password" && <SetPasswordModal user={dialog.user} onClose={close} onDone={users.reload} />}
      {dialog?.kind === "delete" && <DeleteUserModal user={dialog.user} onClose={close} onDone={users.reload} />}
    </>
  );
}

function UserModal({ user, self, onClose, onDone }: { user?: User; self?: boolean; onClose: () => void; onDone: () => void }) {
  const [username, setUsername] = useState("");
  const [name, setName] = useState(user?.name ?? "");
  const [email, setEmail] = useState(user?.email ?? "");
  const [isAdmin, setIsAdmin] = useState(user?.is_admin ?? false);
  const [password, setPassword] = useState("");
  const { error, busy, submit } = useSubmit(onClose, onDone);
  const problem = user ? null : passwordProblem(password, username);
  const save = () => submit(() => user
    ? api.patch(`/users/${user.id}`, { name, email, is_admin: isAdmin })
    : api.post("/users", { username, name, email, is_admin: isAdmin, password }));
  const ready = user || (username.trim() && password && !problem);
  return (
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="user-title">
      <ModalHeader title={user ? `Edit ${user.username}` : "New user"} labelId="user-title" />
      <ModalBody>
        <Form id="user-form" onSubmit={(e) => { e.preventDefault(); save(); }}>
          {error && <Alert variant="danger" isInline isPlain title={error} />}
          {user?.sso && (
            <Alert variant="info" isInline isPlain title="Signs in through single sign-on: the provider updates the name and email at every sign-in, and the system admin right too if admin groups are set up." />
          )}
          {!user && (
            <FormGroup label="Username" isRequired fieldId="user-username">
              <TextInput id="user-username" value={username} onChange={(_e, v) => setUsername(v)} isRequired autoFocus
                maxLength={63} autoCapitalize="none" spellCheck={false} autoComplete="off" />
              <FormHelperText><HelperText><HelperTextItem>
                Lowercase letters, digits, ".", "_", "-" and "@". Can't be changed later.
              </HelperTextItem></HelperText></FormHelperText>
            </FormGroup>
          )}
          <FormGroup label="Name" fieldId="user-name">
            <TextInput id="user-name" value={name} onChange={(_e, v) => setName(v)} maxLength={127} autoFocus={!!user} />
          </FormGroup>
          <FormGroup label="Email" fieldId="user-email">
            <TextInput id="user-email" type="email" value={email} onChange={(_e, v) => setEmail(v)} maxLength={254} />
          </FormGroup>
          {!user && (
            <FormGroup label="Password" isRequired fieldId="user-password">
              <TextInput id="user-password" type="password" value={password} onChange={(_e, v) => setPassword(v)}
                isRequired autoComplete="new-password" validated={problem ? "error" : "default"} />
              <FormHelperText><HelperText><HelperTextItem variant={problem ? "error" : "default"}>
                {problem ?? `At least ${MIN_PASSWORD} characters. Give it to the user; they can change it.`}
              </HelperTextItem></HelperText></FormHelperText>
            </FormGroup>
          )}
          <FormGroup fieldId="user-admin">
            <Checkbox id="user-admin" label="System admin" isChecked={isAdmin} onChange={(_e, v) => setIsAdmin(v)}
              isDisabled={self} description={self ? "You can't remove this from yourself." : "Can do everything in every organization and manage users."} />
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="user-form" isLoading={busy} isDisabled={busy || !ready}>{user ? "Save" : "Create"}</Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

function SetPasswordModal({ user, onClose, onDone }: { user: User; onClose: () => void; onDone: () => void }) {
  const [password, setPassword] = useState("");
  const { error, busy, submit } = useSubmit(onClose, onDone);
  const problem = passwordProblem(password, user.username);
  return (
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="set-password-title">
      <ModalHeader title={`Set password for ${user.username}`} labelId="set-password-title"
        description="Signs the user out everywhere." />
      <ModalBody>
        <Form id="set-password-form" onSubmit={(e) => { e.preventDefault(); void submit(() => api.patch(`/users/${user.id}`, { password })); }}>
          {error && <Alert variant="danger" isInline isPlain title={error} />}
          <FormGroup label="New password" isRequired fieldId="set-password">
            <TextInput id="set-password" type="password" value={password} onChange={(_e, v) => setPassword(v)} isRequired
              autoFocus autoComplete="new-password" validated={problem ? "error" : "default"} />
            <FormHelperText><HelperText><HelperTextItem variant={problem ? "error" : "default"}>
              {problem ?? `At least ${MIN_PASSWORD} characters.`}
            </HelperTextItem></HelperText></FormHelperText>
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="set-password-form" isLoading={busy} isDisabled={busy || !password || !!problem}>Set password</Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

function DeleteUserModal({ user, onClose, onDone }: { user: User; onClose: () => void; onDone: () => void }) {
  const { error, busy, submit } = useSubmit(onClose, onDone);
  return (
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="delete-user-title">
      <ModalHeader title={`Delete user ${user.username}?`} labelId="delete-user-title" titleIconVariant="warning" />
      <ModalBody>
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        The user is signed out. Jobs they launched keep their username. To keep the account, disable it instead.
      </ModalBody>
      <ModalFooter>
        <Button variant="danger" isLoading={busy} isDisabled={busy} onClick={() => submit(() => api.delete(`/users/${user.id}`))}>Delete</Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

/** Changing your own password: needs the current one; your other sessions end. */
export function ChangePasswordModal({ onClose }: { onClose: () => void }) {
  const me = useContext(MeContext);
  const [current, setCurrent] = useState("");
  const [password, setPassword] = useState("");
  const [done, setDone] = useState(false);
  const { error, busy, submit } = useSubmit(() => setDone(true), () => undefined);
  const problem = passwordProblem(password, me?.username ?? "");
  return (
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="change-password-title">
      <ModalHeader title="Change password" labelId="change-password-title"
        description="Signs you out in other browsers and tabs." />
      <ModalBody>
        {done ? (
          <Alert variant="success" isInline isPlain title="Your password was changed." />
        ) : (
          <Form id="change-password-form" onSubmit={(e) => {
            e.preventDefault();
            void submit(() => api.put("/me/password", { current_password: current, new_password: password }));
          }}>
            {error && <Alert variant="danger" isInline isPlain title={error.replace(/^current_password: /, "Current password: ")} />}
            <input type="text" autoComplete="username" value={me?.username ?? ""} hidden readOnly />
            <FormGroup label="Current password" isRequired fieldId="current-password">
              <TextInput id="current-password" type="password" value={current} onChange={(_e, v) => setCurrent(v)}
                isRequired autoFocus autoComplete="current-password" />
            </FormGroup>
            <FormGroup label="New password" isRequired fieldId="new-password">
              <TextInput id="new-password" type="password" value={password} onChange={(_e, v) => setPassword(v)}
                isRequired autoComplete="new-password" validated={problem ? "error" : "default"} />
              <FormHelperText><HelperText><HelperTextItem variant={problem ? "error" : "default"}>
                {problem ?? `At least ${MIN_PASSWORD} characters.`}
              </HelperTextItem></HelperText></FormHelperText>
            </FormGroup>
          </Form>
        )}
      </ModalBody>
      <ModalFooter>
        {done ? <Button onClick={onClose}>Close</Button> : (
          <>
            <Button type="submit" form="change-password-form" isLoading={busy}
              isDisabled={busy || !current || !password || !!problem}>Change password</Button>
            <Button variant="link" onClick={onClose}>Cancel</Button>
          </>
        )}
      </ModalFooter>
    </Modal>
  );
}
