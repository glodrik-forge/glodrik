// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Client for the Glodrik API. Signing in sets the session as a cookie the API keeps HttpOnly (no script here can
// read it), so every tab of the browser is signed in at once. Requests send REQUEST_HEADER, which the API wants with
// the cookie for changes: another site's page can't send it. Signing in and out in one tab tells the others.
import { noteApiVersion } from "./apiVersion";
import { noteCall, noteNoAnswer, startReporting } from "./browserFigures";
import type { Survey } from "./survey";

const REQUEST_HEADER = { "X-Glodrik-Request": "1" };
const SIGNAL_KEY = "glodrik.session"; // localStorage: "in" or "out" with a time, read by the other tabs

/** Whether this browser is signed in: unknown until /me answers, out after a 401 or signing out. */
export type AuthState = "unknown" | "in" | "out";
let auth: AuthState = "unknown";
const listeners = new Set<() => void>();

export const authState = (): AuthState => auth;

function setAuth(next: AuthState, tellOtherTabs = false): void {
  if (tellOtherTabs) {
    try {
      localStorage.setItem(SIGNAL_KEY, `${next} ${Date.now()}`);
    } catch {
      /* private mode: the other tabs notice at their next request */
    }
  }
  if (auth === next) return;
  auth = next;
  for (const l of listeners) l();
}

export function onAuthChange(l: () => void): () => void {
  listeners.add(l);
  return () => listeners.delete(l);
}

// Another tab signed in or out: follow it ("unknown" asks /me again).
if (typeof window !== "undefined") {
  window.addEventListener("storage", (e) => {
    if (e.key !== SIGNAL_KEY || !e.newValue) return;
    if (e.newValue.startsWith("out")) setAuth("out");
    else if (auth === "out") setAuth("unknown"); // a tab on the sign-in page asks /me again
  });
}

/** Signed in here (password or single sign-on): the other tabs on the sign-in page follow. */
export const markSignedIn = (): void => setAuth("in", true);

/** /me answered: this tab is signed in (nothing to tell the others). */
export const confirmSignedIn = (): void => setAuth("in");

export interface User {
  id: string;
  username: string;
  name: string;
  email: string;
  is_admin: boolean;
  disabled: boolean;
  created_at: string;
  last_login_at: string | null;
  /** Signs in through the single sign-on provider: no password in Glodrik. */
  sso: boolean;
  /** The organizations they're a member of (the users list only). */
  organizations?: string[];
  /** How dates read (/me only; components/format.ts). */
  date_format?: string;
}

/** Single sign-on (OpenID Connect), if the API has it set up: the login page's "Sign in with {name}". */
export interface SsoInfo {
  enabled: boolean;
  name: string | null;
}

export async function ssoInfo(): Promise<SsoInfo> {
  try {
    const r = await fetch("/api/oidc");
    return r.ok ? ((await r.json()) as SsoInfo) : { enabled: false, name: null };
  } catch {
    return { enabled: false, name: null };
  }
}

/** Where the sign-on starts: the API sends the browser on to the provider, and back to next afterwards. */
export function ssoLoginUrl(next: string): string {
  return `/api/oidc/login?${new URLSearchParams({ next })}`;
}

// A code works once; React runs effects twice in development, so each code is exchanged once only.
const exchanges = new Map<string, Promise<{ ok: true } | { error: string }>>();

/** After the provider: the API's one-time code for the session (it sets the cookie), or why not. */
export function exchangeSsoCode(code: string): Promise<{ ok: true } | { error: string }> {
  let p = exchanges.get(code);
  if (!p) {
    p = (async () => {
      try {
        const r = await fetch("/api/oidc/exchange", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ code }),
        });
        if (r.ok) return { ok: true as const };
        return {
          error:
            r.status === 401
              ? "The sign-in has expired. Please sign in again."
              : `The backend answered ${r.status}.`,
        };
      } catch {
        return { error: "The backend can't be reached." };
      }
    })();
    exchanges.set(code, p);
  }
  return p;
}

/** Signs in; resolves to an error message, or null once signed in. */
export async function signIn(username: string, password: string): Promise<string | null> {
  let r: Response;
  try {
    r = await fetch("/api/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
  } catch {
    return "The backend can't be reached.";
  }
  if (r.status === 201) {
    markSignedIn();
    return null;
  }
  if (r.status === 401) return "Wrong username or password.";
  if (r.status === 429) {
    const minutes = Math.ceil(Number(r.headers.get("Retry-After") ?? 60) / 60);
    return `Too many failed sign-ins. Try again in ${minutes} minute${minutes === 1 ? "" : "s"}.`;
  }
  return `The backend answered ${r.status}.`;
}

/** Ends the session (the API clears the cookie), here and in the other tabs. */
export async function signOut(): Promise<void> {
  await fetch("/api/session", { method: "DELETE", headers: REQUEST_HEADER }).catch(() => undefined);
  setAuth("out", true);
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

// FastAPI answers {"detail": "..."} or, for validation errors, {"detail": [{loc, msg}, ...]}.
export function errorMessage(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d: { loc?: unknown[]; msg?: string }) => {
        const field = (d.loc ?? []).filter((p) => p !== "body").join(".");
        return field ? `${field}: ${d.msg}` : d.msg;
      })
      .join("; ");
  }
  return `request failed (${status})`;
}

export async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const headers: Record<string, string> = { ...REQUEST_HEADER };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const started = performance.now();
  let r: Response;
  try {
    r = await fetch(`/api${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    });
  } catch (e) {
    if (!signal?.aborted) noteNoAnswer();
    throw e;
  }
  noteCall((performance.now() - started) / 1000, r.status);
  noteApiVersion(r.headers.get("X-Glodrik-Version"));
  if (r.status === 401) setAuth("out");
  if (r.status === 204) return undefined as T;
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new ApiError(r.status, errorMessage(data, r.status));
  return data as T;
}

/** Saves what path answers as a file, with the error in the page if it fails (a plain link would show the API's). */
export async function download(path: string, filename: string): Promise<void> {
  const r = await fetch(`/api${path}`, { headers: REQUEST_HEADER });
  if (r.status === 401) setAuth("out");
  if (!r.ok) throw new ApiError(r.status, errorMessage(await r.json().catch(() => null), r.status));
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Sends a file as the request's body (a collection tarball to the Library; PUT: a namespace's icon), with the
 * API's error if it fails. */
export async function upload<T>(
  path: string,
  file: Blob,
  signal?: AbortSignal,
  method: "POST" | "PUT" = "POST",
): Promise<T> {
  const r = await fetch(`/api${path}`, {
    method,
    headers: {
      ...REQUEST_HEADER,
      "Content-Type":
        method === "PUT" ? file.type || "application/octet-stream" : "application/gzip",
    },
    body: file,
    signal,
  });
  if (r.status === 401) setAuth("out");
  const data = await r.json().catch(() => null);
  if (r.status === 413) throw new ApiError(413, errorMessage(data, 413) || "The file is too large");
  if (!r.ok) throw new ApiError(r.status, errorMessage(data, r.status));
  return data as T;
}

export const api = {
  get: <T>(path: string, signal?: AbortSignal) => request<T>("GET", path, undefined, signal),
  post: <T>(path: string, body: unknown, signal?: AbortSignal) =>
    request<T>("POST", path, body, signal),
  patch: <T>(path: string, body: unknown) => request<T>("PATCH", path, body),
  put: <T>(path: string, body: unknown) => request<T>("PUT", path, body),
  delete: (path: string) => request<void>("DELETE", path),
};

/** Reports what this browser saw, every minute while signed in (browserFigures.ts); past request(), so the
 * reports aren't counted themselves. */
export function reportBrowserFigures(): void {
  startReporting(
    (report) =>
      fetch("/api/browser", {
        method: "POST",
        headers: { ...REQUEST_HEADER, "Content-Type": "application/json" },
        body: JSON.stringify(report),
      }),
    () => auth === "in",
  );
}

// --- resources -----------------------------------------------------------------

/** What the signed-in user may do with an object (the API's access.py). */
export type Capability = "view" | "use" | "run" | "test" | "edit" | "admin";
export const can = (o: { access?: Capability[] } | null | undefined, c: Capability) =>
  !!o?.access?.includes(c);

export interface Organization {
  id: string;
  name: string;
  description: string;
  /** Galaxy and Automation Hub servers for requirements files, in order: credentials of kind galaxy. */
  galaxy_credential_ids: string[];
  /** The machine credential for hosts that get none from host, groups, template or team. */
  default_credential_id: string | null;
  /** Vault credentials every job of the organization gets for vault IDs its own and its team's don't have. */
  default_vault_credential_ids: string[];
  /** What templates run in that have no execution environment of their own or their team's (null: the built-in one). */
  default_execution_environment_id: string | null;
  access: Capability[];
}

export interface Team {
  id: string;
  organization_id: string;
  name: string;
  description: string;
  /** The machine credential for the team's templates' hosts that get none from host, groups or template. */
  default_credential_id: string | null;
  /** Vault credentials the team's jobs get for vault IDs their own don't have; before the organization's. */
  default_vault_credential_ids: string[];
  /** What the team's templates without an execution environment of their own run in (null: the organization's). */
  default_execution_environment_id: string | null;
  access: Capability[];
}

export interface UserGroup {
  id: string;
  organization_id: string;
  name: string;
  description: string;
  /** The single sign-on provider's groups whose members are in it (synced at each sign-in). */
  directory_groups: string[];
  access: Capability[];
  /** In the list: how many members it has. */
  member_count?: number | null;
}

/** What an organization or a team holds, as far as the user sees it (GET /organizations/{id}/summary,
 * /teams/{id}/summary): their Details' counts. */
export interface PlaceSummary {
  templates: number;
  folders: number;
  projects: number;
  inventories: number;
  credentials: number;
  environments: number;
  notifiers: number;
  /** An organization's. */
  teams?: number | null;
  groups?: number | null;
}

export interface Member {
  user_id: string;
  username: string;
  name: string;
  /** "local": added here; "oidc": from the provider's groups at sign-in. */
  source: string;
}

/** A member of an organization (its Members tab): in one of its groups, or with a role of their own in it. */
export interface OrgMember {
  user_id: string;
  username: string;
  name: string;
  disabled: boolean;
  /** For organization admins only. */
  last_login_at: string | null;
  groups: { id: string; name: string; source: string }[];
  /** Their own, not their groups'. */
  roles: Grant[];
}

export const ROLES = ["viewer", "use", "operator", "tester", "editor", "admin"] as const;
export type Role = (typeof ROLES)[number];
/** What a removal can take away (a grant with role "removal"). */
export type Removable = Exclude<Capability, "admin">;
export type ScopeType =
  | "organization"
  | "team"
  | "folder"
  | "template"
  | "credential"
  | "gateway"
  | "inventory"
  | "project"
  | "execution_environment"
  | "namespace";

export interface Grant {
  id: string;
  organization_id: string;
  /** A "removal" grant restricts capabilities without assigning a role. */
  role: Role | "removal";
  removes?: Removable[] | null;
  /** "system": a system admin, who has every role everywhere without a grant. */
  scope_type: ScopeType | "system";
  scope_id: string;
  user_id: string | null;
  username: string | null;
  group_id: string | null;
  group_name: string | null;
  /** Shared with this team (role "use"). */
  grantee_team_id?: string | null;
  grantee_team_name?: string | null;
  inherited: boolean;
  /** The user's full name, if set. */
  user_display_name?: string | null;
  group_member_count?: number | null;
  /** The name of the scope the grant is on. */
  scope_name?: string | null;
}

/** Credentials, gateways, inventories and projects: a team's, or the organization's if team_id is null. */
export interface Owned {
  organization_id: string;
  team_id: string | null;
  /** The teams it's shared with: their objects may use it too. */
  shared_team_ids?: string[];
  access?: Capability[];
}

/** May an object owned by owner (a team's id; null: the organization's) refer to obj? Only to the organization's,
 * its team's and what's shared with its team; the organization's own objects only to the organization's. The API
 * refuses the rest (references.py). undefined: no owner chosen yet, so nothing is left out. */
export function usableBy(
  obj: { team_id: string | null; shared_team_ids?: string[] },
  owner: string | null | undefined,
): boolean {
  if (owner === undefined || obj.team_id === null) return true;
  return owner !== null && (obj.team_id === owner || (obj.shared_team_ids ?? []).includes(owner));
}

export interface Folder {
  id: string;
  team_id: string;
  name: string;
  parent_id: string | null;
  path: string[];
  template_count: number;
  access: Capability[];
}

/** waiting: for the sync it runs after. */
export type JobStatus =
  | "waiting"
  | "pending"
  | "running"
  | "successful"
  | "failed"
  | "error"
  | "canceled";
export const FINISHED: JobStatus[] = ["successful", "failed", "error", "canceled"];

/** ansible-playbook's options a template sets and a job ran with; empty, false or 0: Ansible's default. */
export interface RunOptions {
  /** --tags and --skip-tags, comma-separated ("web,db"). */
  job_tags: string;
  skip_tags: string;
  /** The job type: true is Check (--check), false Run. */
  check_mode: boolean;
  diff_mode: boolean;
  /** 0 to 5: -v to -vvvvv. */
  verbosity: number;
  /** 0: the project's ansible.cfg, else Ansible's 5. */
  forks: number;
  start_at_task: string;
  force_handlers: boolean;
  /** --become for every play. */
  become: boolean;
}

export interface Template extends RunOptions {
  id: string;
  team_id: string;
  name: string;
  description: string;
  folder_id: string | null;
  folder_path: string[];
  project_id: string;
  playbook: string;
  /** A template of Glodrik's ("run_commands", every team has one; "update_glodrik", in the team Glodrik): its name,
   * project, playbook, survey and prompts for inventory and limit are fixed; it can't be copied or deleted. */
  built_in: string | null;
  /** A branch, tag or commit of its own; every launch syncs it first. */
  branch: string | null;
  inventory_id: string | null; // null: each launch chooses one (the inventory prompt)
  /** A machine credential for the hosts that get none from their host or groups (it doesn't win over them). */
  credential_id: string | null;
  /** Ansible Vault passwords, one --vault-id each; what they decrypt is masked in the output. */
  vault_credential_ids: string[];
  /** Application credentials (environment, NetBox): their variables and files in the playbook's environment. */
  application_credential_ids: string[];
  /** Its own execution environment; null: the team's default, else the organization's, else the built-in one. */
  execution_environment_id: string | null;
  /** What it runs in, with its image, and where that's set (read only; null: there's none). */
  effective_execution_environment_id: string | null;
  execution_environment_from: "template" | "team" | "organization" | "built_in" | null;
  ee_image: string | null;
  /** Never empty: "all" for every host. */
  limit: string;
  /** What a launch may choose instead of the template's settings. */
  prompts: Prompt[];
  delegate_hosts: string[];
  /** Only the hosts its plays match and delegate_hosts; otherwise every inventory host and hosts added at run time. */
  strict_scope: boolean;
  /** Its jobs may run at the same time; otherwise one waits for the one before it. */
  allow_simultaneous: boolean;
  /** Its jobs get the hosts' stored facts and store what they gather. */
  fact_cache: boolean;
  extra_vars: Record<string, unknown>;
  /** A dynamic survey, in the API's normal form, and the YAML it was made from. */
  survey: Survey | null;
  survey_source: string | null;
  /** Off: launches, schedules, webhooks and host requests leave the survey out; it stays as it is. */
  survey_enabled: boolean;
  /** The password questions with a default (set apart, never shown); an empty answer gets it. */
  survey_password_defaults: string[];
  /** Seconds a job may run; 0: no limit. */
  timeout_seconds: number;
  /** Launch by webhook: on or off; who may call is in its secrets. */
  webhook_enabled: boolean;
  webhook_secret_count: number;
  /** Host requests: a host of the inventory asks for a run of itself, with its own token or a client certificate
   * that the CA credential signed; reported address: connect to the address the host reports, for that job. */
  host_requests_enabled: boolean;
  host_request_auth: "token" | "certificate";
  host_request_ca_id: string | null;
  host_request_match: HostMatchRule[];
  host_request_reported_address: boolean;
  last_job: {
    id: string;
    status: JobStatus;
    created_at: string;
    finished_at: string | null;
  } | null;
  access: Capability[];
}

/** What a template may let a launch choose (prompt on launch). */
export type Prompt =
  | "inventory"
  | "credential"
  | "vault_credentials"
  | "application_credentials"
  | "execution_environment"
  | "branch"
  | "limit"
  | "extra_vars"
  | "timeout"
  | Exclude<keyof RunOptions, "force_handlers" | "become">;

/** A launch's (or a schedule's) choices for the template's prompts; left out: the template's. */
export interface LaunchChoices extends Partial<Omit<RunOptions, "force_handlers" | "become">> {
  timeout_seconds?: number;
  inventory_id?: string;
  credential_id?: string;
  vault_credential_ids?: string[];
  application_credential_ids?: string[];
  execution_environment_id?: string;
  branch?: string;
}

export type TemplateInput = Omit<
  Template,
  | "id"
  | "built_in"
  | "folder_path"
  | "last_job"
  | "access"
  | "survey"
  | "survey_source"
  | "ee_image"
  | "effective_execution_environment_id"
  | "execution_environment_from"
  | "webhook_secret_count"
  | "survey_enabled"
  | "survey_password_defaults"
  | "host_request_auth"
  | "host_request_ca_id"
  | "host_request_match"
  | "host_request_reported_address"
> & { survey?: unknown; survey_source?: string | null };

export interface Named extends Owned {
  id: string;
  name: string;
}

/** A role or collection of a synced commit: from the repository, or installed from the requirements files. */
export interface ContentItem {
  name: string;
  path: string;
  source: "repository" | "requirements";
  version: string | null;
  description: string | null;
  /** A role's meta/main.yml (galaxy_info and dependencies) or a collection's manifest beyond the fields above;
   * syncs before 2026-11-27 have none. */
  meta?: Record<string, unknown> | null;
  /** A role of a collection: the collection's name. */
  collection?: string | null;
}

/** An installation-wide setting (GET /settings): its value (never a secret's), where it comes from (the environment
 * locks it), the variable that would set it, and its default. */
export interface SettingItem {
  key: string;
  env: string;
  source: "environment" | "settings" | "default";
  value: unknown;
  set: boolean;
  default: unknown;
}

/** A playbook of a synced commit. */
export interface ContentPlaybook {
  path: string;
  name: string | null;
  plays?: Record<string, unknown>[];
  plays_more?: number;
  /** Each play's tags (its own and its tasks'), from ansible-playbook --list-tags; tags_error: why Ansible couldn't
   * list them; neither: not listed (syncs before 2026-12-01). */
  tags?: { play: string; tags: string[] }[];
  tags_error?: string;
}

/** What a branch's latest successful sync found (GET /projects/{id}/content?branch=). */
export interface ProjectContent {
  branch: string | null;
  revision: string;
  content_revision: string | null;
  synced_at: string;
  job_id: string;
  /** name: the first play's name; plays: every play's options but tasks, handlers and variables (syncs before
   * 2026-11-27 have none); plays_more: the plays that didn't fit. */
  playbooks: ContentPlaybook[];
  roles: ContentItem[];
  collections: ContentItem[];
}

/** project: an inventory sync after its project's sync brought a new commit. */
export type JobTrigger =
  | "manual"
  | "relaunch"
  | "webhook"
  | "host_request"
  | "launch"
  | "project"
  | "schedule"
  | "external"
  | "cli";

/** When a schedule runs (the API's recurrence.py). */
export type Frequency = "once" | "minutes" | "hours" | "days" | "weeks" | "months";
export type Weekday = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";
export interface Rule {
  frequency: Frequency;
  interval: number;
  start: string;
  times: string[];
  weekdays: Weekday[];
  monthdays: number[];
  weekdays_of_month: { nth: number; weekday: Weekday }[];
  end: string | null;
}
export type ScheduleTarget = "template" | "project" | "inventory_source" | "remote_source";
export interface Schedule {
  id: string;
  organization_id: string;
  name: string;
  description: string;
  target_type: ScheduleTarget;
  target_id: string;
  target_name: string;
  inventory_id: string | null;
  /** The target's team (null: the organization's). */
  team_id: string | null;
  template_id: string | null;
  project_id: string | null;
  inventory_source_id: string | null;
  remote_source_id: string | null;
  enabled: boolean;
  timezone: string;
  rule: Rule;
  /** The rule in plain words. */
  text: string;
  overlap: "skip" | "run";
  limit: string | null;
  extra_vars: Record<string, unknown>;
  /** A template's: what its runs choose for the template's other prompts. */
  choices: LaunchChoices;
  survey: Record<string, unknown>;
  secret_var_names: string[];
  /** Who created or last changed it; its runs are for the target's team (team_id) or organization. */
  changed_by: string | null;
  next_run_at: string | null;
  last_run_at: string | null;
  last_job: {
    id: string;
    status: JobStatus;
    created_at: string;
    finished_at: string | null;
  } | null;
  /** Why the last due run started no job, until one starts. */
  last_error: string | null;
  created_at: string;
  access: Capability[];
}

/** A job's hosts by their worst result; total: the hosts in scope, processed: those with results so far. */
export interface HostOutcomes {
  total: number;
  processed: number;
  ok: number;
  changed: number;
  failed: number;
  unreachable: number;
}

/** The job runs list's status filter values (failed includes error, queued pending and waiting). */
export type RunStatus = "successful" | "failed" | "error" | "canceled" | "running" | "queued";

export interface JobRun extends Job {
  inventory_name: string | null;
  hosts: HostOutcomes | null;
}

/** How many job runs are at a team's top level (folder_id null) or in a folder (GET /job-runs/places). */
export interface JobPlaceCount {
  team_id: string | null;
  folder_id: string | null;
  count: number;
}

export interface JobRuns {
  total: number;
  items: JobRun[];
  /** The matching runs per status, ignoring the status filter. */
  statuses: Record<RunStatus, number>;
  templates: { id: string; name: string }[];
  inventories: { id: string; name: string }[];
}

/** What an inventory sync changed. */
export interface InventoryChanges {
  hosts_added: number;
  hosts_changed: number;
  hosts_removed: number;
  groups_added: number;
  groups_changed: number;
  groups_removed: number;
}

/** An external run's facts. */
export interface ExternalInfo {
  controller?: string;
  user?: string;
  cwd?: string;
  ansible_version?: string;
  plugin_version?: string;
  check_mode?: boolean;
  diff?: boolean;
  tags?: string[];
  skip_tags?: string[];
  inventories?: string[];
  git?: { commit?: string; branch?: string; remote?: string; dirty?: boolean };
  /** The reporting token's name. */
  token?: string;
  /** A test run's (the glodrik CLI): its version, and the uploaded working copy. */
  cli_version?: string;
  upload?: { sha256: string; size: number; files?: number };
  install_requirements?: boolean;
  roles_path?: string[];
  collections_path?: string[];
}

/** A team's token for reporting external runs; the value only when it's created. */
export interface ReportToken {
  id: string;
  organization_id: string;
  team_id: string;
  name: string;
  created_by: string | null;
  created_at: string;
  last_used_at: string | null;
  token?: string;
}

export interface Job extends RunOptions {
  id: string;
  /** Shown as #1847: in launch order over all jobs. */
  number: number;
  /** playbook, project_sync (template_name is then the project's name) or inventory_sync (template_name:
   * "inventory / source"). */
  kind:
    | "playbook"
    | "project_sync"
    | "inventory_sync"
    | "external"
    | "library_import"
    | "library_sync";
  /** What started it: a user's launch or sync, a relaunch, a push or its template's webhook (webhook), a launch
   * that syncs first. */
  trigger: JobTrigger;
  /** Launched by its template's webhook. */
  webhook_info?: JobWebhook | null;
  /** Launched by a host request (relaunches keep it): the host, where it connected (null: the inventory's address),
   * how it proved who it is, and the variables its request gave. */
  host_request?: JobHostRequest | null;
  /** One job only: what its commit was last told. */
  commit_status?: CommitStatus | null;
  schedule_id: string | null;
  schedule_name: string | null;
  /** The template's playbook at launch. */
  playbook: string | null;
  /** The execution environment it ran in, as at launch (null for runs that name none). */
  ee_image?: string | null;
  execution_environment_id?: string | null;
  project_id: string | null;
  /** The commit the job ran, or the one a sync fetched; null for local projects. */
  project_revision: string | null;
  /** The branch synced or launched from; null: the remote's default. */
  project_branch: string | null;
  /** The submodules' commits the job ran. */
  project_submodules: Submodule[];
  /** The content commit the job ran: its commit plus the sync's installed collections and roles. */
  project_content_revision: string | null;
  /** Seconds the job may run from its start; 0: no limit. */
  timeout_seconds: number;
  /** A playbook job's scope: true only the planned hosts; false every inventory host and hosts added at run time. */
  strict_scope?: boolean | null;
  /** A playbook job: it got and stored the hosts' facts (its template's fact cache). */
  fact_cache?: boolean;
  /** The worker the API dispatched the job to, and why a pending job has none yet. */
  assigned_worker: string | null;
  pending_reason: string | null;
  /** Since when no worker could take it; it ends with an error after the dispatcher's limit (an hour by default). */
  no_worker_since?: string | null;
  /** What a running job's worker does before the job's output starts, and since when. */
  step?: string | null;
  step_started_at?: string | null;
  /** A running job's cancel was requested; its worker stops it. */
  cancel_requested_at: string | null;
  /** Who canceled the job (also before it ran). */
  canceled_by: string | null;
  /** From the worker, e.g. LFS files that stayed pointer files. */
  warnings: string[];
  /** The project sync this job waited for before running. */
  sync_job_id: string | null;
  /** The inventory syncs it waited for (sources with update on launch). */
  inventory_sync_ids: string[];
  organization_id: string;
  team_id: string | null;
  template_id: string | null;
  template_name: string;
  inventory_id: string | null;
  /** An inventory sync's source, and what it changed. */
  inventory_source_id?: string | null;
  inventory_changes?: InventoryChanges | null;
  /** The Library's jobs: an import's namespace, a sync's remote source and what it brought. */
  library_namespace_id?: string | null;
  library_remote_source_id?: string | null;
  library_result?: LibrarySyncResult | null;
  launched_by: string | null;
  status: JobStatus;
  limit: string | null;
  extra_vars: Record<string, unknown>;
  /** Secret survey answers: their names; not in extra_vars. */
  secret_var_names: string[];
  rc: number | null;
  ee_digest: string | null;
  scope: string[];
  error: string | null;
  worker: string | null;
  event_count: number | null;
  certificate_issued_at: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  summarized_at: string | null;
  output_deleted_at: string | null;
  /** An external run's: where and how it ran, as the glodrik.report callback plugin reported it. */
  external?: ExternalInfo | null;
}

export interface JobEvent {
  counter: number;
  event: string;
  host: string | null;
  task: string | null;
  stdout: string;
  status: ResultStatus | null;
  created_at: string;
}

// --- results and summaries ----------------------------------------------------

/** Task results, as filters and in summaries. */
export const RESULTS = ["ok", "changed", "failed", "ignored", "unreachable", "skipped"] as const;
export type ResultStatus = (typeof RESULTS)[number];

/** As in Ansible's PLAY RECAP: ok includes changed. */
export interface Counts {
  ok: number;
  changed: number;
  failed: number;
  ignored: number;
  unreachable: number;
  skipped: number;
}

export interface JobHost extends Counts {
  host: string;
  rescued: number;
  started_at: string | null;
  finished_at: string | null;
  duration: number | null;
}

export interface JobTask extends Counts {
  play: string | null;
  task: string | null;
  task_path: string | null;
  action: string | null;
  hosts: number;
  duration_total: number;
  duration_max: number;
  started_at: string | null;
  finished_at: string | null;
}

export interface HostJob extends JobHost {
  job: Job;
}

/** Where a variable's value comes from in a variable preview: Ansible's layer, and the file and line in the project. */
export interface VarOrigin {
  layer: string;
  path: string | null;
  line: number | null;
}
export interface PreviewVar {
  value: unknown;
  from: VarOrigin;
  /** The values it replaced, the one just below first. */
  replaced: { value: unknown; from: VarOrigin }[];
  /** A string in it holds a template, rendered only when the job runs. */
  templated: boolean;
}
export interface PreviewPlay {
  name: string;
  hosts: string | null;
  applies: boolean;
  vars: Record<string, PreviewVar>;
  error: string | null;
}
/** What a template's playbook gives a host's plays, worked out by Ansible on a worker. */
export interface VariablePreview {
  id: string;
  template_id: string;
  host: string;
  status: "pending" | "running" | "done" | "failed";
  worker: string | null;
  project_revision: string | null;
  project_branch: string | null;
  result: {
    ansible: string;
    plays: PreviewPlay[];
    error: string | null;
    warnings?: string[];
    connection?: {
      credential: { id: string; from: string } | null;
      gateway: { id: string; from: string } | null;
    };
  } | null;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  /** The credentials and gateways the result refers to, by id: their names and kinds (a credential's type, or
   * "gateway"). */
  refs: Record<string, { name: string; kind: string }>;
  vaults: {
    vault_id: string;
    credential_id: string;
    name: string;
    kind: string;
    source: "template" | "team" | "organization";
  }[];
  /** The template has a survey: worked out without its answers. */
  survey: boolean;
}

/** A job in a group's history: its hosts (in the group now, also through child groups) by their worst result there,
 * and how long the slowest took. */
export interface GroupJob {
  job: Job;
  hosts: number;
  failed: number;
  unreachable: number;
  changed: number;
  ok: number;
  duration: number | null;
}

/** Output filters; the API keeps task headers, play headers and the recap around matches. */
export interface OutputFilter {
  host?: string;
  status?: ResultStatus[];
  task?: string;
}

export function filterQuery(f: OutputFilter): string {
  const q = new URLSearchParams();
  if (f.host) q.set("host", f.host);
  for (const s of f.status ?? []) q.append("status", s);
  if (f.task) q.set("task", f.task);
  return q.toString();
}

// --- inventories -------------------------------------------------------------------

export interface Inventory extends Owned {
  id: string;
  name: string;
  description: string;
  host_count: number;
  group_count: number;
  /** Direct hosts (made in Glodrik, in the UI or with the API), also those sources report too. */
  manual_host_count: number;
  /** Hosts jobs leave out: switched off, or disabled by a source's enabled variable. */
  disabled_host_count: number;
  /** Its sources in their order, as the inventories list shows them. */
  sources: SourceSummary[];
  /** Its own variables for "all", the direct layer; vars_in_effect: with its sources' (one inventory only). */
  vars: Record<string, unknown>;
  vars_in_effect?: Record<string, unknown> | null;
  /** The sources' group_vars/all that set any, in source order (one inventory only). */
  source_vars?:
    | { id: string; name: string; position: number; vars: Record<string, unknown> }[]
    | null;
  /** For hosts that get no gateway from themselves or their groups; set by hand. */
  gateway_id: string | null;
  /** The worker zone of hosts that get none from themselves or their groups; set by hand. */
  zone_id?: string | null;
  /** glodrik_credential, glodrik_gateway and glodrik_zone in a source's "all" variables: the whole inventory's,
   * beating those set by hand (one inventory only). */
  sourced_credential?: SourcedRef | null;
  sourced_gateway?: SourcedRef | null;
  sourced_zone?: SourcedRef | null;
}

/** A worker zone (Topology › Zones): workers in a network of their own that run the jobs of the hosts set to it.
 * workers: those in it; used: the inventories, hosts, groups and sources set to it. */
export interface Zone {
  id: string;
  name: string;
  description: string;
  workers: string[];
  used: number;
  created_at: string;
}

/** A credential or gateway an inventory source sets by name (glodrik_credential, glodrik_gateway). It beats the one
 * set by hand, which stays for when the source no longer sets it. */
export interface SourcedRef {
  id: string;
  source: SourceRef;
}

/** An inventory source in the inventories list; sync_started_at: when its latest sync started. */
export interface SourceSummary {
  id: string;
  name: string;
  sync_status: JobStatus | null;
  sync_error: string | null;
  sync_job_id: string | null;
  synced_at: string | null;
  sync_started_at: string | null;
}

/** A jump host jobs reach hosts through. */
/** A gateway, or a gateway group (kind "group"): members instead of an address, port and via; a job gets one
 * reachable member. */
export interface Gateway extends Owned {
  id: string;
  name: string;
  kind: "gateway" | "group";
  address: string | null;
  port: number | null;
  via_id: string | null;
  member_ids: string[];
}

/** A group of an inventory. hosts and children: from every claim; sourced_*: those a source put there, which
 * can't be removed directly. manual and sources as for hosts. */
export interface Group {
  id: string;
  name: string;
  hosts: string[];
  children: string[];
  vars: Record<string, unknown>;
  priority: number | null;
  /** Set by hand; sourced_*: set by a source, which wins. */
  credential_id: string | null;
  gateway_id: string | null;
  zone_id?: string | null;
  sourced_credential: SourcedRef | null;
  sourced_gateway: SourcedRef | null;
  sourced_zone?: SourcedRef | null;
  manual: boolean;
  sources: SourceRef[];
  sourced_hosts: string[];
  sourced_children: string[];
}

/** A host's latest result on an inventory: its worst in the newest job with results for it. */
export interface HostResult {
  host: string;
  result: "failed" | "unreachable" | "changed" | "ok";
  job_id: string;
  job_number: number;
  at: string;
}

/** A source reporting a host or group. */
export interface SourceRef {
  id: string;
  name: string;
}

/** A host's facts as the last job with the fact cache stored them; facts null if none are. expired: older than the
 * settings' fact cache hours, so jobs don't get them. */
export interface HostFacts {
  facts: Record<string, unknown> | null;
  gathered_at: string | null;
  job_id: string | null;
  job_number: number | null;
  expired: boolean;
  max_age_hours: number;
}

/** One changed fact; the last of a long change only counts how many more changed. A value null: it didn't exist. */
export interface FactChange {
  path: string;
  before?: unknown;
  after?: unknown;
  more?: number | null;
}

/** What a job changed in a host's facts. */
export interface HostFactChange {
  id: string;
  time: string;
  job_id: string | null;
  job_number: number | null;
  changes: FactChange[];
}

export interface Host {
  id: string;
  name: string;
  address: string;
  /** null: its groups' or credential's, else the connection's default. */
  port: number | null;
  vars: Record<string, unknown>;
  /** Set by hand; sourced_*: set by a source, which wins. */
  credential_id: string | null;
  gateway_id: string | null;
  zone_id?: string | null;
  sourced_credential: SourcedRef | null;
  sourced_gateway: SourcedRef | null;
  sourced_zone?: SourcedRef | null;
  /** Direct (also when sources report it too). */
  manual: boolean;
  /** The sources reporting it, in their order; while any does, only credential, gateway and enabled change. */
  sources: SourceRef[];
  /** Switched on by hand. */
  enabled: boolean;
  /** The sources whose enabled variable disables it. Jobs leave it out while it's off or any of these. */
  disabled_by: SourceRef[];
  /** It has a token for host requests, which a job of a template that takes them handed it. */
  host_request_token: boolean;
}

/** What a source reads: a path in a project, or an application through its inventory plugin. */
export type SourceKind = "project" | "netbox" | "foreman" | "aws" | "checkmk";
export const SOURCE_KINDS: Record<SourceKind, string> = {
  project: "Project",
  netbox: "NetBox",
  foreman: "Foreman / Red Hat Satellite",
  aws: "Amazon EC2",
  checkmk: "Checkmk",
};

/** An inventory source: ansible-inventory on a path in a project, or a plugin with options. Its
 * permissions are the inventory's: edit to change it, use to sync it. */
export interface InventorySource {
  id: string;
  inventory_id: string;
  name: string;
  description: string;
  /** Its place in the order: later sources' variables win. */
  position: number;
  kind: SourceKind;
  /** The plugin's options; a project's source has none. */
  options: Record<string, unknown>;
  project_id: string | null;
  path: string;
  /** A branch, tag or commit of its own (the project must allow a branch per template); null: the project's. */
  branch: string | null;
  /** ansible-inventory's --limit: the hosts it holds; "": all. */
  limit: string;
  verbosity: number;
  /** null: Glodrik's management EE. */
  execution_environment_id: string | null;
  credential_ids: string[];
  /** For the project's vaulted files ansible-inventory reads. */
  vault_credential_ids: string[];
  proxy_credential_id: string | null;
  ca_credential_id: string | null;
  sync_after_project: boolean;
  keep_if_unread: boolean;
  update_on_launch: boolean;
  update_cache_seconds: number;
  timeout_seconds: number;
  /** The host variable (a dotted path) that says whether a host is enabled, and the value meaning it is
   * (empty: a true value); "" for none. */
  enabled_var: string;
  enabled_value: string;
  /** For the hosts it reports that get none from themselves or their groups; glodrik_credential and
   * glodrik_gateway in its variables win. */
  credential_id: string | null;
  gateway_id: string | null;
  /** The worker zone its syncs run in; null: the main zone. */
  zone_id?: string | null;
  /** The project commit its last successful sync read, and when that was. */
  revision: string | null;
  synced_at: string | null;
  sync_job_id: string | null;
  sync_status: JobStatus | null;
  sync_error: string | null;
  sync_step?: SyncStep | null;
  /** Hosts it reports, and those only it holds (removing it deletes them). */
  host_count: number;
  exclusive_host_count: number;
}

// --- credentials and projects --------------------------------------------------------

/** ssh: machine credentials for hosts and groups; scm: source control, for git projects. */
/** A submodule as synced: its path and commit. */
export interface Submodule {
  path: string;
  commit: string;
}

export type CredentialKind =
  | "ssh"
  | "scm"
  | "proxy"
  | "ca"
  | "galaxy"
  | "netbox"
  | "foreman"
  | "aws"
  | "checkmk"
  | "environment"
  | "smtp"
  | "entra"
  | "vault"
  | "registry";
export const CREDENTIAL_KINDS: Record<CredentialKind, string> = {
  ssh: "Machine",
  scm: "Source control",
  proxy: "Proxy",
  ca: "Certificate authorities",
  galaxy: "Galaxy / Automation Hub / Library",
  netbox: "NetBox",
  foreman: "Foreman / Red Hat Satellite",
  aws: "Amazon Web Services",
  checkmk: "Checkmk",
  environment: "Environment",
  smtp: "Mail server (SMTP)",
  entra: "Microsoft Entra app",
  vault: "Ansible Vault",
  registry: "Container registry",
};

/** An environment credential's entry: a variable, or a file whose path the variable names. Values are secret. */
export interface EnvironmentEntry {
  name: string;
  file: boolean;
}

/** How many certificates a PEM text holds. */
export const countCertificates = (pem: string | null) =>
  (pem?.match(/-----BEGIN CERTIFICATE-----/g) ?? []).length;

/** Secrets are write-only: the API only says which ones are set. */
/** What a worker found in an execution environment's image. */
export interface Inspection {
  digest: string | null;
  python: string | null;
  ansible_core: string | null;
  ansible_runner: string | null;
  collections: { name: string; version: string | null }[];
  tools: Record<string, boolean>;
  os: string | null;
}

export type PullPolicy = "missing" | "always" | "never";
export const PULL_POLICIES: Record<PullPolicy, string> = {
  missing: "If missing",
  always: "Always",
  never: "Never",
};

/** An image jobs run in, owned like a credential. */
export interface ExecutionEnvironment extends Owned {
  id: string;
  name: string;
  description: string;
  image: string;
  pull: PullPolicy;
  registry_credential_id: string | null;
  /** Glodrik's management EE, one per organization. */
  built_in: boolean;
  inspection: Inspection | null;
  inspection_status: "pending" | "running" | "ok" | "failed" | null;
  inspection_error: string | null;
  inspection_worker: string | null;
  inspected_at: string | null;
  /** What jobs need and the inspected image lacks. */
  missing: string[];
  /** In the list: how many templates and inventory sources use it, or organizations and teams by default, seen or not. */
  use_count?: number;
  created_at: string;
  updated_at: string;
}

export interface EnvironmentWorker {
  name: string;
  state: string;
  has_image: boolean;
  digest: string | null;
}
export interface ProjectUse {
  id: string;
  name: string;
  kind: "template" | "inventory_source" | "remote_source";
  path: string;
  inventory_id: string | null;
}
/** What uses a project: what the user sees, and how many others there are. */
export interface ProjectUsage {
  uses: ProjectUse[];
  hidden: number;
}
export interface InventoryUse {
  id: string;
  name: string;
  playbook: string;
}
/** The templates using an inventory: what the user sees, and how many others there are. */
export interface InventoryUsage {
  uses: InventoryUse[];
  hidden: number;
}
export interface EnvironmentUse {
  id: string;
  name: string;
  /** organization, team: as their default. */
  kind: "organization" | "team" | "template" | "inventory_source";
  inventory_id: string | null;
}
/** Where an environment is used: what the user sees, and how many others there are. */
export interface EnvironmentUsage {
  uses: EnvironmentUse[];
  hidden: number;
}

export type Platform = "unix" | "windows";
/** A machine credential's connection settings. Unset ones come from the hosts' variables (which win), else the default. */
export interface ConnectionSettings {
  type?: "psrp" | "winrm" | "ssh" | null;
  auth?: "negotiate" | "kerberos" | "ntlm" | "credssp" | "basic" | "certificate" | null;
  protocol?: "https" | "http" | null;
  port?: number | null;
  cert_validation?: boolean | null;
  message_encryption?: "auto" | "always" | "never" | null;
  shell_type?: "cmd" | "powershell" | null;
  /** For Kerberos, where DNS doesn't know them. */
  domain_controllers?: string[] | null;
}

export interface Credential extends Owned {
  id: string;
  name: string;
  kind: CredentialKind;
  username: string;
  /** A proxy's or Galaxy server's URL. */
  url: string | null;
  /** A Galaxy credential's SSO token URL (Automation Hub). */
  auth_url: string | null;
  /** A CA credential's certificates (PEM), or the CAs of a mail server or Windows hosts; not secret. */
  certificates: string | null;
  /** An environment credential's entries, without their values. */
  environment: EnvironmentEntry[] | null;
  /** A machine credential's hosts, and how they're connected to; null for other kinds. */
  platform: Platform | null;
  connection: ConnectionSettings | null;
  has_ssh_private_key: boolean;
  has_password: boolean;
  has_become_password: boolean;
  has_ssh_key_passphrase: boolean;
  has_client_certificate: boolean;
  /** A machine credential's secrets each launch enters instead of storing them (ASKABLE). */
  ask_at_launch: string[];
  created_at: string;
  updated_at: string;
  /** In the list: how many places it's set, seen or not. */
  use_count?: number | null;
}

/** A machine credential that asks secrets at launch, and which (POST /templates/{id}/asked-credentials). */
export interface AskedCredential {
  id: string;
  name: string;
  ask_at_launch: string[];
}

/** Where a credential is set (GET /credentials/{id}/usage), as what (role). */
export interface CredentialUse {
  kind:
    | "organization"
    | "team"
    | "project"
    | "template"
    | "inventory_source"
    | "host"
    | "group"
    | "execution_environment"
    | "notifier";
  id: string;
  name: string;
  role: string;
  /** A host's, group's or inventory source's inventory. */
  inventory_id: string | null;
}
export interface CredentialUsage {
  uses: CredentialUse[];
  hidden: number;
}

export interface Project extends Owned {
  id: string;
  name: string;
  description: string;
  /** built_in: the playbooks of Glodrik's own templates (Run commands), coming with the worker; can't be changed. */
  kind: "git" | "local" | "built_in";
  path: string | null;
  url: string | null;
  branch: string | null;
  credential_id: string | null;
  update_on_launch: boolean;
  /** A launch reuses a successful sync younger than this. */
  update_cache_seconds: number;
  allow_branch_override: boolean;
  /** Submodules follow their branch instead of the pinned commit. */
  track_submodules: boolean;
  lfs: boolean;
  skip_tls_verify: boolean;
  proxy_direct: boolean;
  /** Seconds a sync may run; 0: no limit. */
  sync_timeout_seconds: number;
  /** Install collections/requirements.yml and roles/requirements.yml into a content commit. */
  install_requirements: boolean;
  /** The last sync's content commit (commit plus installed collections and roles). */
  content_revision: string | null;
  /** The sync's HTTP(S) proxy and extra certificate authorities: credentials of kind proxy and ca. */
  proxy_credential_id: string | null;
  ca_credential_id: string | null;
  /** The last sync's submodules. */
  submodules: Submodule[];
  /** The last successful sync's commit and the playbooks found in it. */
  revision: string | null;
  playbooks: string[];
  synced_at: string | null;
  sync_job_id: string | null;
  sync_status: JobStatus | null;
  /** The branch of the last successful sync: without a branch set, the repository's default branch. */
  synced_branch: string | null;
  /** Why the last sync failed, in short; null after a successful one. */
  sync_error: string | null;
  /** While a sync runs: the sync playbook's task it's at, out of the tasks the last successful sync ran
   * (null: nothing to go by), and the task's name. */
  sync_step?: SyncStep | null;
  /** Sync on push: a push to the project's branch syncs it, signed with one of its webhook secrets. */
  sync_on_push: boolean;
  webhook_secret_count: number;
  /** When the latest sync started (while it waits: was requested). */
  sync_started_at?: string | null;
}

/** A secret a webhook's caller signs with (or sends); the secret itself only when it's made. A template's also has
 * its source and, for a git server, the credential that reports each job's result to the commit. */
export interface WebhookSecret {
  id: string;
  name: string;
  created_by: string | null;
  created_at: string;
  last_used_at: string | null;
  secret?: string;
  source?: WebhookSource;
  credential_id?: string | null;
}

export interface JobHostRequest {
  host: string;
  address: string | null;
  auth: "token" | "certificate";
  vars: string[];
}

/** A template's host requests: the URL hosts call (null: no host request address, or the API has no secret for the
 * proxy's port; ready says whether both are there), and its settings. */
export interface TemplateHostRequests {
  url: string | null;
  ready: boolean;
  enabled: boolean;
  auth: "token" | "certificate";
  ca_id: string | null;
  match: HostMatchRule[];
  reported_address: boolean;
}

/** Where a client certificate names its host (a DNS name or IP address of its subject alternative names, or its
 * subject's common name) and what it must say, with the host's variables as {{ name }}. Any rule may match. */
export interface HostMatchRule {
  field: "san_dns" | "san_ip" | "subject_cn";
  value: string;
}

/** Who calls a template's webhook with a secret: any system (generic), or a git server (bitbucket: Data Center). */
export type WebhookSource = "generic" | "github" | "gitlab" | "gitea" | "bitbucket";

/** A template's webhook: the URL's path (the host is Glodrik's), whether it's on, and its secrets. Its jobs run for
 * the template's team. */
export interface TemplateWebhook {
  path: string;
  webhook_enabled: boolean;
  secrets: WebhookSecret[];
}

export interface JobWebhook {
  source: WebhookSource;
  /** The secret's name the call came with. */
  secret: string | null;
  event: "generic" | "push" | "pull_request";
  branch: string | null;
  commit: string | null;
  reports_status: boolean;
  /** Why the result isn't reported. */
  status_error: string | null;
  /** The survey answers and extra variables its body gave. */
  vars: string[];
}

export interface CommitStatus {
  state: "pending" | "success" | "failure" | "error" | "canceled";
  status: "pending" | "sent" | "failed";
  attempts: number;
  last_error: string | null;
  sent_at: string | null;
}

export interface Webhooks {
  /** What git servers call; the host is Glodrik's. */
  path: string;
  sync_on_push: boolean;
  secrets: WebhookSecret[];
}

export interface SyncStep {
  step: number;
  steps: number | null;
  task: string | null;
}

export const shortCommit = (c: string | null | undefined) => (c ? c.slice(0, 12) : "");

/** The project statistics tab's own figures (GET /projects/{id}/stats); and its charts' data. */
export interface Compared {
  current: number | null;
  previous: number | null;
}

export interface ProjectStats {
  start: string;
  end: string;
  runs: Compared;
  successful_percent: Compared;
  median_duration: Compared;
  hosts: Compared;
  /** Days with jobs (in the time zone asked for): runs, how they ended (error: the job couldn't run), durations. */
  days: {
    day: string;
    runs: number;
    median_duration: number | null;
    p95_duration: number | null;
    successful: number;
    failed: number;
    error: number;
    canceled: number;
    /** Asked per project (sync activity's by_project): the project. */
    object_id?: string | null;
  }[];
  /** Job starts per weekday (Monday first) and hour, in the time zone asked for. */
  heatmap: number[][];
  /** The 8 most run playbooks (null: from before jobs recorded it), with their failures. */
  playbooks: { playbook: string | null; runs: number; failed: number }[];
  /** The 8 templates on an inventory with the most failures. */
  hotspots: {
    template_id: string | null;
    template_name: string;
    inventory_id: string | null;
    inventory_name: string | null;
    failed: number;
  }[];
  /** Syncs in the period that fetched a new commit, oldest first. */
  commits: { time: string; revision: string; branch: string | null; job_id: string }[];
  /** An inventory's: the 8 most run templates (by their name then), with their failures. */
  templates?: { template_id: string | null; template_name: string; runs: number; failed: number }[];
  /** An inventory's: the 8 hosts with the most failed jobs (host_id null: no longer in it); unreachable apart. */
  failing_hosts?: { host: string; host_id: string | null; failed: number; unreachable: number }[];
  syncs: {
    count: number;
    successful_percent: number | null;
    median_duration: number | null;
    recent: { id: string; status: JobStatus; created_at: string }[];
    last_failure: string | null;
    last_failure_job_id: string | null;
  };
  filters: {
    templates: { id: string; name: string }[];
    inventories: { id: string; name: string }[];
    branches: (string | null)[];
    ee_images: string[];
  };
}

/** An entry of the audit log (glodrik-api's audit.py). */
export interface AuditEntry {
  id: number;
  time: string;
  /** user, system (actor_name is the reason, e.g. "push (github)") or anonymous (a failed sign-in) */
  actor_type: "user" | "system" | "anonymous";
  actor_id: string | null;
  actor_name: string;
  source: string | null;
  forwarded_for: string | null;
  user_agent: string | null;
  request_id: string | null;
  /** "<object type>.<verb>", e.g. project.updated, session.failed */
  action: string;
  object_type: string;
  object_id: string | null;
  object_name: string;
  parent_type: string | null;
  parent_id: string | null;
  organization_id: string | null;
  team_id: string | null;
  /** created and deleted: the values; updated: {field: {old, new}}; secrets only as "set" or "changed" */
  changes: Record<string, unknown>;
}

export interface AuditPage {
  total: number;
  items: AuditEntry[];
  /** Filter choices from the matching entries, each ignoring its own filter. */
  object_types: string[];
  actors: string[];
}

/** Entries per day (in the time zone asked for) and category, days with entries only. */
export interface AuditActivity {
  days: {
    day: string;
    configuration: number;
    access: number;
    authentication: number;
    runs: number;
  }[];
}

export interface AuditCheck {
  ok: boolean;
  entries: number;
  broken_at: number | null;
  reason: string | null;
}

// --- notifications -------------------------------

export type NotifyEvent = "started" | "succeeded" | "failed" | "not_started";
export type SubscriptionScope =
  | "organization"
  | "team"
  | "folder"
  | "template"
  | "project"
  | "inventory"
  | "namespace"
  | "remote_source";
export interface Notifier extends Owned {
  id: string;
  name: string;
  description: string;
  /** email: through credential_id (smtp) from sender to recipients; teams: to a Workflows webhook, with an
   * optional Entra app (credential_id, kind entra). */
  kind: "email" | "teams" | "slack";
  credential_id: string | null;
  sender: string;
  /** teams, slack: whether the webhook URL is stored (it's secret), and where it posts (a host; Slack: with the workspace). */
  has_webhook_url: boolean;
  webhook_host: string | null;
  recipients: string[];
  /** Whoever launched the job gets it too (for a schedule's, whoever last changed the schedule). */
  notify_launcher: boolean;
  /** The time zone of the times in its mails. */
  timezone: string;
  /** Whether failed tasks' output goes in its mails. */
  include_output: boolean;
  created_at: string;
  /** In the list: where it's attached, seen or not. */
  use_count?: number;
  /** In the list: its notifications of the last 30 days by status. */
  deliveries?: Record<"sent" | "failed" | "pending", number>;
}
/** A notifier's mail as it would be sent (GET /notifiers/{id}/preview). */
export interface MailPreview {
  subject: string;
  text: string;
  html: string;
  /** false: the API has no GLODRIK_URL, so mails have no links to the job. */
  links: boolean;
  /** A Teams notifier's Adaptive Card. */
  card: Record<string, unknown> | null;
  /** A Slack notifier's message (Block Kit). */
  slack: Record<string, unknown> | null;
}
export interface Subscription {
  id: string;
  notifier_id: string;
  /** null: the notifier isn't visible to the user. */
  notifier_name: string | null;
  scope_type: SubscriptionScope;
  scope_id: string;
  scope_name: string;
  events: NotifyEvent[];
  created_at: string;
  editable: boolean;
  /** Set on a place above the one listed (?inherited=true): its jobs notify through it too. */
  inherited?: boolean;
}
export interface Notification {
  id: string;
  notifier_id: string;
  event: NotifyEvent | "test";
  job_id: string | null;
  schedule_id: string | null;
  detail: string | null;
  subject: string | null;
  recipients: string[];
  status: "pending" | "sent" | "failed";
  attempts: number;
  last_error: string | null;
  created_at: string;
  sent_at: string | null;
}

/** GET /api/overview: the Overview page's figures. */
export interface OverviewFigures {
  completed: number;
  successful: number;
  failed: number;
  error: number;
  canceled: number;
  median_duration: number | null;
  p95_duration: number | null;
}
export interface AttentionItem {
  kind: "template" | "project" | "inventory_source" | "schedule";
  id: string;
  name: string;
  /** "Job #1844 · Production Linux", "Project sync", … */
  context: string;
  detail: string;
  at: string;
  job_id: string | null;
  inventory_id: string | null;
  /** A project or source the user may sync. */
  can_retry: boolean;
}
export interface Overview {
  current: OverviewFigures;
  previous: OverviewFigures;
  days: {
    day: string;
    runs: number;
    successful: number;
    failed: number;
    error: number;
    canceled: number;
    median_duration: number | null;
    p95_duration: number | null;
  }[];
  active: JobRun[];
  active_total: number;
  active_running: number;
  attention: AttentionItem[];
  attention_total: number;
  recent: JobRun[];
  projects: Record<"synced" | "syncing" | "failed" | "never" | "local", number>;
  sources: Record<"synced" | "syncing" | "failed" | "never" | "static", number>;
}

/** GET /api/search. */
export type SearchKind =
  | "template"
  | "project"
  | "inventory"
  | "host"
  | "credential"
  | "execution_environment"
  | "namespace"
  | "collection"
  | "role"
  | "job";
export interface SearchHit {
  id: string;
  name: string;
  detail: string | null;
  parent_id: string | null;
  /** A credential's kind, a job's status. */
  type: string | null;
  number: number | null;
  time: string | null;
}
export interface SearchGroup {
  kind: SearchKind;
  total: number;
  hits: SearchHit[];
}
export interface SearchResult {
  q: string;
  groups: SearchGroup[];
}

/** The Library: namespaces, collections and roles, their versions, remote sources. */
export interface NamespaceLink {
  name: string;
  url: string;
}
export interface Namespace extends Owned {
  id: string;
  name: string;
  description: string;
  links: NamespaceLink[];
  /** Filled by remote sources' syncs, not by publishing. */
  synced: boolean;
  /** Its icon's SHA-256 (NamespaceAvatar); null: none. */
  avatar_sha256: string | null;
  /** Where the icon came from: uploaded, or a sync's copy of the remote source's. */
  avatar_source: "upload" | "sync" | null;
  created_at: string;
  collection_count: number;
  role_count: number;
  latest_at: string | null;
}
/** A collection or a role (kind) of the Library. */
export interface Collection extends Owned {
  id: string;
  kind: "collection" | "role";
  namespace_id: string;
  namespace: string;
  name: string;
  /** The highest imported version; null while nothing is imported. */
  latest_version: string | null;
  description: string;
  tags: string[];
  deprecated: boolean;
  synced: boolean;
  /** The namespace's icon's SHA-256; null: none. */
  namespace_avatar: string | null;
  version_count: number;
  created_at: string;
  updated_at: string;
}
/** A role in a collection's latest version: name and description are the role's, the rest the collection's. */
export interface CollectionRole extends Collection {
  collection_id: string;
  collection: string;
}
export type VersionState = "importing" | "ok" | "failed";
export type VersionSource = "publish" | "upload" | "sync";
export interface CollectionVersion {
  id: string;
  collection_id: string;
  version: string;
  state: VersionState;
  source: VersionSource;
  sha256: string;
  size: number;
  requires_ansible: string | null;
  import_job_id: string | null;
  import_error: string | null;
  published_by: string | null;
  remote_source_id: string | null;
  remote_source_name: string | null;
  created_at: string;
  imported_at: string | null;
}
export interface CollectionDetail extends Collection {
  versions: CollectionVersion[];
}
export interface LibraryContent {
  content_type: string;
  name: string;
  description: string;
}
export interface Dependency {
  name: string;
  version: string;
  collection_id: string | null;
  satisfied: boolean;
}
export interface CollectionVersionDetail extends CollectionVersion {
  manifest: Record<string, unknown>;
  readme: string;
  contents: LibraryContent[];
  dependencies: Dependency[];
}
export interface CollectionUse {
  project_id: string;
  project_name: string;
  version: string | null;
  synced_at: string | null;
}
export interface Dependent {
  collection_id: string;
  name: string;
  version: string;
  requires: string;
}
export interface RemoteCollection {
  name: string;
  version: string | null;
}
/** A role to sync: ns.role or a whole namespace, and one version (a tag) or all by the filters. A git source's
 * has no version but may have a path: the role's directory, or the directory of a namespace's roles. */
export interface RemoteRole extends RemoteCollection {
  path?: string | null;
}
export interface RemoteSource extends Owned {
  id: string;
  name: string;
  description: string;
  /** galaxy: a Galaxy server; git: a repository with roles, its tags or a branch's commits the versions. */
  kind: "galaxy" | "git";
  /** A git source's project, whose connection it uses (url empty then). */
  project_id: string | null;
  /** Empty with a project, and for a Galaxy server with a credential: the credential's server. */
  url: string;
  /** Where its syncs go: the project's repository, the Galaxy credential's server, else url. */
  server_url: string;
  credential_id: string | null;
  proxy_credential_id: string | null;
  ca_credential_id: string | null;
  /** The worker zone its syncs run in; null: the main zone. */
  zone_id?: string | null;
  skip_tls_verify: boolean;
  proxy_direct: boolean;
  collections: RemoteCollection[];
  roles: RemoteRole[];
  /** git: the versions are the tags (all the filters pick, or git_tag) or a branch's commits (git_branch, else
   * the project's branch or the default one). */
  git_mode: "tags" | "branch";
  git_tag: string | null;
  git_branch: string | null;
  version_regex: string | null;
  latest_count: number | null;
  ansible_version: string | null;
  prereleases: boolean;
  dependencies: boolean;
  timeout_seconds: number;
  sync_job_id: string | null;
  sync_status: JobStatus | null;
  sync_error: string | null;
  synced_at: string | null;
  /** The list's: when the latest sync started (while it waits: was asked). */
  sync_started_at?: string | null;
  created_at: string;
}
export interface LibrarySyncResult {
  imported: number;
  failed: number;
  refused: number;
  /** Versions the source brought that its filters no longer pick, deleted by the sync. */
  removed?: number;
  collections: string[];
}
