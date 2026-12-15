// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Administration › Users (docs: design/users-and-permissions.md): every account, for system admins, as a list like
// the others (search, filters, New user at the top); new and edited on a form page of their own (UserFormPage), the
// password among them; enabling and deleting in the row's menu. What they may do comes from roles in the organizations.

import {
  Alert,
  Button,
  Checkbox,
  EmptyState,
  EmptyStateBody,
  Flex,
  Form,
  FormGroup,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  PageSection,
  SearchInput,
  TextInput,
  Title,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
} from "@patternfly/react-core";
import CheckIcon from "@patternfly/react-icons/dist/esm/icons/check-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useContext, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { type AuditActivity, api, type User } from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { ChartCard, HBars, Legend, ShareBar, TimeBars, useChartTokens } from "../charts";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { FilterSelect } from "../components/FilterSelect";
import { Helper, Section } from "../components/FormCard";
import { formatDate, formatTime, TIME_ZONE } from "../components/format";
import { initials } from "../components/GrantAccess";
import { KindTitle } from "../components/KindTitle";
import { RowActions } from "../components/RowActions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useLoad } from "../components/useLoad";
import { useUrlSearch } from "../components/useUrlSearch";
import { MeContext } from "../me";
import "./project-form.css";
import { ErrorPage } from "../components/ErrorPage";
import { useSort } from "../components/useSort";
import { failedLoad } from "../errorPages";

/** Same rule as the API (schemas.MIN_PASSWORD). */
export const MIN_PASSWORD = 12;

export function passwordProblem(password: string, username: string): string | null {
  if (!password) return null;
  if (password.length < MIN_PASSWORD) return `At least ${MIN_PASSWORD} characters.`;
  if (password.toLowerCase() === username.trim().toLowerCase()) return "Must not be the username.";
  return null;
}

/** A new password typed twice: ready when it's valid and both match (or, where it's optional, both are empty). */
export function passwordReady(
  password: string,
  confirm: string,
  username: string,
  required: boolean,
): boolean {
  if (!password && !confirm) return !required;
  return !!password && !passwordProblem(password, username) && password === confirm;
}

/** The new password and its confirmation, side by side: everywhere a password is set. `note` follows the length. */
function NewPasswordFields({
  id,
  label,
  username,
  password,
  confirm,
  onPassword,
  onConfirm,
  required,
  note,
}: {
  id: string;
  label: string;
  username: string;
  password: string;
  confirm: string;
  onPassword: (v: string) => void;
  onConfirm: (v: string) => void;
  required: boolean;
  note: string;
}) {
  const problem = passwordProblem(password, username);
  const mismatch = !!confirm && confirm !== password;
  return (
    <div className="glodrik-form-grid">
      <FormGroup label={label} isRequired={required} fieldId={id}>
        <TextInput
          id={id}
          type="password"
          value={password}
          onChange={(_e, v) => onPassword(v)}
          isRequired={required}
          autoComplete="new-password"
          validated={problem ? "error" : "default"}
        />
        <Helper variant={problem ? "error" : undefined}>
          {problem ?? `At least ${MIN_PASSWORD} characters. ${note}`}
        </Helper>
      </FormGroup>
      <FormGroup label="Confirm password" isRequired={required} fieldId={`${id}-confirm`}>
        <TextInput
          id={`${id}-confirm`}
          type="password"
          value={confirm}
          onChange={(_e, v) => onConfirm(v)}
          isRequired={required}
          autoComplete="new-password"
          validated={mismatch ? "error" : "default"}
        />
        {mismatch && <Helper variant="error">Doesn't match.</Helper>}
      </FormGroup>
    </div>
  );
}

const ROLE_OPTIONS = [
  { value: "admin", label: "System admin" },
  { value: "user", label: "User" },
];
const SIGN_IN_OPTIONS = [
  { value: "password", label: "Password" },
  { value: "sso", label: "Single sign-on" },
];
const STATE_OPTIONS = [
  { value: "active", label: "Active" },
  { value: "disabled", label: "Disabled" },
];
const SEEN_OPTIONS = [
  { value: "week", label: "Last 7 days" },
  { value: "month", label: "Last 30 days" },
  { value: "older", label: "Longer ago" },
  { value: "never", label: "Never" },
];
const NO_ORG = "\u0000none"; // the Organization filter's "None": in no organization
const DAY = 864e5;

/** When a user last signed in, as the Last sign-in filter and chart group it. */
export function seenBucket(u: Pick<User, "last_login_at">, now = Date.now()): string {
  if (!u.last_login_at) return "never";
  const age = now - new Date(u.last_login_at).getTime();
  return age <= 7 * DAY ? "week" : age <= 30 * DAY ? "month" : "older";
}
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
  const [seen, setSeen] = useState<string[]>([]);
  const [deleting, setDeleting] = useState<User | null>(null);
  const [error, setError] = useState<string | null>(null);
  const all = useMemo(() => users.data ?? [], [users.data]);
  const orgOptions = useMemo(
    () => [
      ...[...new Set(all.flatMap((u) => u.organizations ?? []))]
        .sort()
        .map((o) => ({ value: o, label: o })),
      ...(all.some((u) => !u.organizations?.length) ? [{ value: NO_ORG, label: "None" }] : []),
    ],
    [all],
  );
  const q = search.trim().toLowerCase();
  // Each chart counts what the other filters leave, without its own: its other parts stay choosable.
  const matches = (u: User, skip?: "seen" | "org") =>
    (!q || [u.username, u.name, u.email].some((v) => v.toLowerCase().includes(q))) &&
    (!roles.length || roles.includes(u.is_admin ? "admin" : "user")) &&
    (!signIns.length || signIns.includes(u.sso ? "sso" : "password")) &&
    (!states.length || states.includes(u.disabled ? "disabled" : "active")) &&
    (skip === "org" ||
      !orgs.length ||
      (u.organizations?.length ? u.organizations : [NO_ORG]).some((o) => orgs.includes(o))) &&
    (skip === "seen" || !seen.length || seen.includes(seenBucket(u)));
  const shown = all.filter((u) => matches(u));
  const { sorted, th } = useSort(
    shown,
    {
      name: (u) => u.name || u.username,
      email: (u) => u.email,
      role: (u) => (u.is_admin ? 0 : 1),
      signin: (u) => (u.sso ? 1 : 0),
      orgs: (u) => (u.organizations ?? []).join(", "),
      last: (u) => (u.last_login_at ? -new Date(u.last_login_at).getTime() : null),
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, JSON.stringify([q, roles, signIns, states, orgs, seen]));
  const filtered = !!(
    q ||
    roles.length ||
    signIns.length ||
    states.length ||
    orgs.length ||
    seen.length
  );
  const clearFilters = () => {
    setSearch("");
    setRoles([]);
    setSignIns([]);
    setStates([]);
    setOrgs([]);
    setSeen([]);
  };
  const pick = (chosen: string[], set: (v: string[]) => void) => (k: string) =>
    set(chosen.length === 1 && chosen[0] === k ? [] : [k]);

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
        <Flex
          justifyContent={{ default: "justifyContentSpaceBetween" }}
          alignItems={{ default: "alignItemsFlexStart" }}
        >
          <div>
            <Title headingLevel="h1">Users</Title>
            <p className="glodrik-muted">
              Everyone who can sign in. What they may do comes from their roles in the
              organizations.
            </p>
          </div>
          <Button icon={<PlusIcon />} onClick={() => navigate("/users/new")}>
            New user
          </Button>
        </Flex>
        {all.length > 0 && (
          <UserCharts
            bySeen={all.filter((u) => matches(u, "seen"))}
            byOrg={all.filter((u) => matches(u, "org"))}
            orgOptions={orgOptions}
            seen={seen}
            orgs={orgs}
            onSeen={pick(seen, setSeen)}
            onOrg={pick(orgs, setOrgs)}
          />
        )}
      </PageSection>
      <PageSection isFilled>
        {(users.error || error) && (
          <Alert variant="danger" isInline title={users.error ?? error} className="pf-v6-u-mb-md" />
        )}
        <div className="glodrik-panel">
          <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
            <ToolbarContent>
              <ToolbarItem>
                <SearchInput
                  aria-label="Find a user"
                  placeholder="Find a user…"
                  value={search}
                  onChange={(_e, v) => setSearch(v)}
                  onClear={() => setSearch("")}
                  style={{ minWidth: "18rem" }}
                />
              </ToolbarItem>
              <ToolbarGroup variant="filter-group">
                <FilterSelect
                  category="Role"
                  options={ROLE_OPTIONS}
                  chosen={roles}
                  onChange={setRoles}
                />
                <FilterSelect
                  category="Sign-in"
                  options={SIGN_IN_OPTIONS}
                  chosen={signIns}
                  onChange={setSignIns}
                />
                <FilterSelect
                  category="State"
                  options={STATE_OPTIONS}
                  chosen={states}
                  onChange={setStates}
                />
                <FilterSelect
                  category="Last sign-in"
                  options={SEEN_OPTIONS}
                  chosen={seen}
                  onChange={setSeen}
                />
                {orgOptions.length > 1 && (
                  <FilterSelect
                    category="Organization"
                    options={orgOptions}
                    chosen={orgs}
                    onChange={setOrgs}
                  />
                )}
              </ToolbarGroup>
            </ToolbarContent>
          </Toolbar>
          <Table aria-label="Users" variant="compact" className="glodrik-members">
            <Thead>
              <Tr>
                <Th sort={th("name")}>User</Th>
                <Th sort={th("email")}>Email</Th>
                <Th sort={th("role")}>Role</Th>
                <Th sort={th("signin")}>Sign-in</Th>
                <Th sort={th("orgs")} modifier="nowrap">
                  Organizations
                </Th>
                <Th sort={th("last")} modifier="nowrap">
                  Last sign-in
                </Th>
                <Th screenReaderText="Actions" />
              </Tr>
            </Thead>
            <Tbody>
              {paging.shown.map((u) => {
                const self = u.id === me?.id;
                return (
                  <Tr key={u.id}>
                    <Td dataLabel="User">
                      <div className="glodrik-row-identity">
                        <span className="glodrik-avatar" aria-hidden>
                          {initials(u.name || u.username)}
                        </span>
                        <div>
                          <div>
                            <Link to={`/users/${u.id}/edit`} className="glodrik-name-link">
                              {u.name || u.username}
                            </Link>
                            {self && (
                              <>
                                {" "}
                                <span className="glodrik-tag">You</span>
                              </>
                            )}
                            {u.disabled && (
                              <>
                                {" "}
                                <span className="glodrik-tag">Disabled</span>
                              </>
                            )}
                          </div>
                          {u.name && u.name !== u.username && (
                            <div className="glodrik-muted">{u.username}</div>
                          )}
                        </div>
                      </div>
                    </Td>
                    <Td dataLabel="Email" className="glodrik-break">
                      {u.email || none()}
                    </Td>
                    <Td dataLabel="Role">
                      {u.is_admin ? <span className="glodrik-role">System admin</span> : "User"}
                    </Td>
                    <Td dataLabel="Sign-in" modifier="nowrap">
                      {u.sso ? "Single sign-on" : "Password"}
                    </Td>
                    <Td dataLabel="Organizations">
                      {u.organizations?.length ? (
                        <span className="glodrik-tags">
                          {u.organizations.map((o) => (
                            <span key={o} className="glodrik-tag">
                              {o}
                            </span>
                          ))}
                        </span>
                      ) : (
                        none("None")
                      )}
                    </Td>
                    <Td dataLabel="Last sign-in" modifier="nowrap">
                      {u.last_login_at ? formatTime(u.last_login_at) : none("Never")}
                    </Td>
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowActions
                        name={u.username}
                        edit={`/users/${u.id}/edit`}
                        remove={
                          self ? { disabled: "You can't delete yourself" } : () => setDeleting(u)
                        }
                        more={[
                          u.disabled
                            ? { label: "Enable", onClick: () => void setDisabled(u, false) }
                            : {
                                label: "Disable",
                                warning: true,
                                onClick: () => void setDisabled(u, true),
                                disabled: self && "You can't disable yourself",
                              },
                        ]}
                      />
                    </Td>
                  </Tr>
                );
              })}
            </Tbody>
          </Table>
          {users.data && !shown.length && (
            <EmptyState titleText="No user matches" headingLevel="h2" variant="sm">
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
        {all.length > 0 && <TableFooter {...paging.footer} />}
      </PageSection>
      {deleting && (
        <ConfirmModal
          title="Delete user?"
          confirm="Delete user"
          icon={<TrashIcon />}
          action={() => api.delete(`/users/${deleting.id}`)}
          onClose={() => setDeleting(null)}
          onDone={() => {
            setDeleting(null);
            users.reload();
          }}
        >
          <UserItem user={deleting} />
          <p>
            They're signed out. Jobs they launched keep their username. To keep the account, disable
            it instead.
          </p>
        </ConfirmModal>
      )}
    </>
  );
}

const dayKey = (d: Date) =>
  new Date(d.getTime() - d.getTimezoneOffset() * 60e3).toISOString().slice(0, 10);

/** Above the list: sign-ins of the last 30 days from the audit log (successful and failed), when users last signed
 * in and how many are in each organization; the last two, a part or bar sets the filter. */
function UserCharts({
  bySeen,
  byOrg,
  orgOptions,
  seen,
  orgs,
  onSeen,
  onOrg,
}: {
  bySeen: User[];
  byOrg: User[];
  orgOptions: { value: string; label: string }[];
  seen: string[];
  orgs: string[];
  onSeen: (k: string) => void;
  onOrg: (k: string) => void;
}) {
  const t = useChartTokens();
  const start = useMemo(() => {
    const d = new Date(Date.now() - 29 * DAY);
    d.setHours(0, 0, 0, 0);
    return d;
  }, []);
  const activity = (action: string) => (sig: AbortSignal) =>
    api.get<AuditActivity>(
      `/audit/activity?action=${action}&start=${encodeURIComponent(start.toISOString())}&tz=${encodeURIComponent(TIME_ZONE)}`,
      sig,
    );
  const ok = useLoad(activity("session.created"), [start]);
  const failed = useLoad(activity("session.failed"), [start]);
  const days = useMemo(
    () =>
      Array.from({ length: 30 }, (_, i) => dayKey(new Date(start.getTime() + i * DAY + 12 * 36e5))),
    [start],
  );
  const perDay = (a?: AuditActivity) => {
    const m = new Map((a?.days ?? []).map((d) => [d.day, d.authentication]));
    return days.map((d) => m.get(d) ?? 0);
  };
  const okDays = perDay(ok.data);
  const failedDays = perDay(failed.data);
  const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);
  const seenColors: Record<string, string> = {
    week: t.success,
    month: t.teal,
    older: t.warning,
    never: t.neutral,
  };
  const parts = SEEN_OPTIONS.map((o) => ({
    key: o.value,
    label: o.label,
    color: seenColors[o.value]!,
    value: bySeen.filter((u) => seenBucket(u) === o.value).length,
  }));
  const plural = (n: number) => `${n} user${n === 1 ? "" : "s"}`;
  return (
    <div className="glodrik-stats-row glodrik-page-charts">
      <ChartCard
        title="Sign-ins"
        subtitle={`Last 30 days: ${sum(okDays)} successful, ${sum(failedDays)} failed`}
        link={{ to: "/audit?range=30d&kind=sessions", list: "sign-ins" }}
      >
        {ok.error || failed.error ? (
          <Alert variant="danger" isInline isPlain title={ok.error ?? failed.error} />
        ) : (
          <TimeBars
            label="Sign-ins per day, successful and failed"
            labels={days.map((d) => formatDate(`${d}T12:00:00`, { year: false }))}
            series={[
              { key: "ok", label: "Successful", color: t.success, data: okDays },
              { key: "failed", label: "Failed", color: t.danger, data: failedDays },
            ]}
            height={150}
          />
        )}
      </ChartCard>
      <ChartCard title="Last sign-in" subtitle={plural(bySeen.length)}>
        <div className="glodrik-share">
          <ShareBar parts={parts} label="Users by last sign-in" onPartClick={onSeen} />
          <Legend
            direction="row"
            label="Users by last sign-in: filter the list"
            selected={seen}
            items={parts}
            onSelect={onSeen}
          />
        </div>
      </ChartCard>
      <ChartCard title="Users by organization" subtitle={plural(byOrg.length)}>
        <HBars
          label="Users per organization; select one to filter the list"
          categories={orgOptions.map((o) => o.label)}
          series={[
            {
              key: "users",
              label: "Users",
              color: t.admin,
              data: orgOptions.map(
                (o) =>
                  byOrg.filter((u) =>
                    (u.organizations?.length ? u.organizations : [NO_ORG]).includes(o.value),
                  ).length,
              ),
            },
          ]}
          height={Math.max(80, orgOptions.length * 26)}
          onBarClick={(i) => {
            const o = orgOptions[i];
            if (o) onOrg(o.value);
          }}
          chosen={orgOptions.flatMap((o, i) => (orgs.includes(o.value) ? [i] : []))}
        />
      </ChartCard>
    </div>
  );
}

/** The user a dialog is about, as its bordered list. */
function UserItem({ user }: { user: User }) {
  return (
    <DialogObject
      label="User"
      icon={
        <span className="glodrik-avatar" aria-hidden>
          {initials(user.name || user.username)}
        </span>
      }
      name={user.name || user.username}
      detail={user.username}
    />
  );
}

/** A user, new (/users/new) or edited (/users/{id}/edit), on the form page blueprint. */
export function UserFormPage() {
  const { id } = useParams();
  const user = useLoad(
    (s) => (id ? api.get<User>(`/users/${id}`, s) : Promise.resolve(undefined)),
    [id],
  );
  const failed = failedLoad(user);
  if (failed) return <ErrorPage {...failed} />;
  if (id && !user.data) {
    return (
      <PageSection>
        {user.error ? (
          <Alert variant="danger" isInline title={user.error} />
        ) : (
          <span className="glodrik-muted">Loading…</span>
        )}
      </PageSection>
    );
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
  const ready =
    (!!user || !!username.trim()) &&
    passwordReady(password, confirm, user?.username ?? username, !user);
  const back = user ? `/users?q=${encodeURIComponent(user.username)}` : "/users";
  useBreadcrumb(
    user ? [{ label: user.username, to: back }, { label: "Edit" }] : [{ label: "New user" }],
  );

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!ready || busy) return;
    setBusy(true);
    setError(null);
    try {
      const saved = user
        ? await api.patch<User>(`/users/${user.id}`, {
            name,
            email,
            is_admin: isAdmin,
            ...(password ? { password } : {}),
          })
        : await api.post<User>("/users", {
            username: username.trim(),
            name,
            email,
            is_admin: isAdmin,
            password,
          });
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
          <span className="glodrik-muted">
            <span className="glodrik-required">*</span> Required
          </span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="user-form" onSubmit={submit} className="glodrik-form-main glodrik-form-narrow">
          {error && <Alert variant="danger" isInline title={error} />}
          {user?.sso && (
            <Alert
              variant="info"
              isInline
              title="Signs in through single sign-on: the provider sets the name and email at every
              sign-in, and the system admin role too where admin groups are set up."
            />
          )}
          <Section title="Account">
            <div className="glodrik-form-grid">
              <FormGroup
                label="Username"
                isRequired={!user}
                fieldId="u-username"
                className="glodrik-form-wide"
              >
                <TextInput
                  id="u-username"
                  value={user ? user.username : username}
                  onChange={(_e, v) => setUsername(v)}
                  isRequired={!user}
                  isDisabled={!!user}
                  autoFocus={!user}
                  maxLength={63}
                  autoCapitalize="none"
                  spellCheck={false}
                  autoComplete="off"
                />
                {!user && (
                  <Helper>
                    Lowercase letters, digits, ".", "_", "-" and "@". Can't be changed later.
                  </Helper>
                )}
              </FormGroup>
              <FormGroup label="Name" fieldId="u-name">
                <TextInput
                  id="u-name"
                  value={name}
                  onChange={(_e, v) => setName(v)}
                  maxLength={127}
                  autoFocus={!!user}
                />
              </FormGroup>
              <FormGroup label="Email" fieldId="u-email">
                <TextInput
                  id="u-email"
                  type="email"
                  value={email}
                  onChange={(_e, v) => setEmail(v)}
                  maxLength={254}
                />
              </FormGroup>
            </div>
          </Section>
          {!user?.sso && (
            <Section title="Password">
              <NewPasswordFields
                id="u-password"
                label={user ? "New password" : "Password"}
                username={user?.username ?? username}
                password={password}
                confirm={confirm}
                onPassword={setPassword}
                onConfirm={setConfirm}
                required={!user}
                note={user ? "Signs them out everywhere." : "They can change it."}
              />
            </Section>
          )}
          <Section title="Role">
            <Checkbox
              id="u-admin"
              label="System admin"
              isChecked={isAdmin}
              onChange={(_e, v) => setIsAdmin(v)}
              isDisabled={self}
              description={
                self
                  ? "You can't take this from yourself."
                  : "Does everything in every organization and manages users."
              }
            />
          </Section>
          <div className="glodrik-form-actions">
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>
              Cancel
            </Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !ready}>
              {user ? "Save changes" : "Create user"}
            </Button>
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
    <Modal
      isOpen
      onClose={busy ? undefined : onClose}
      variant="small"
      aria-labelledby="change-password-title"
    >
      <ModalHeader title="Change password" labelId="change-password-title" />
      <ModalBody className="glodrik-dialog-body">
        {done ? (
          <Alert variant="success" isInline isPlain title="Your password was changed." />
        ) : (
          <Form
            id="change-password-form"
            onSubmit={(e) => {
              e.preventDefault();
              void submit(() =>
                api.put("/me/password", { current_password: current, new_password: password }),
              );
            }}
          >
            {error && (
              <Alert
                variant="danger"
                isInline
                title={error.replace(/^current_password: /, "Current password: ")}
              />
            )}
            <input type="text" autoComplete="username" value={me?.username ?? ""} hidden readOnly />
            <FormGroup label="Current password" isRequired fieldId="current-password">
              <TextInput
                id="current-password"
                type="password"
                value={current}
                onChange={(_e, v) => setCurrent(v)}
                isRequired
                autoFocus
                autoComplete="current-password"
              />
            </FormGroup>
            <NewPasswordFields
              id="new-password"
              label="New password"
              username={me?.username ?? ""}
              password={password}
              confirm={confirm}
              onPassword={setPassword}
              onConfirm={setConfirm}
              required
              note="Signs you out in other browsers and tabs."
            />
          </Form>
        )}
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        {done ? (
          <Button onClick={onClose}>Close</Button>
        ) : (
          <>
            <Button variant="secondary" onClick={onClose} isDisabled={busy}>
              Cancel
            </Button>
            <Button
              type="submit"
              form="change-password-form"
              icon={<CheckIcon />}
              isLoading={busy}
              isDisabled={
                busy || !current || !passwordReady(password, confirm, me?.username ?? "", true)
              }
            >
              Change password
            </Button>
          </>
        )}
      </ModalFooter>
    </Modal>
  );
}
