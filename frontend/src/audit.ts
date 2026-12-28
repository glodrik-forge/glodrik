// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Words for the audit log's entries (glodrik-api's audit.py): the audit log page, an object's history and
// the user's own sign-ins use them.
import type { AuditEntry } from "./api";

export const OBJECT_TYPES: Record<string, string> = {
  organization: "Organization",
  team: "Team",
  user_group: "Group",
  grant: "Access",
  user: "User",
  credential: "Credential",
  gateway: "Gateway",
  inventory: "Inventory",
  host: "Host",
  inventory_group: "Inventory group",
  inventory_source: "Inventory source",
  project: "Project",
  webhook_secret: "Webhook secret",
  folder: "Folder",
  template: "Template",
  worker: "Worker",
  update: "Update of Glodrik",
  job: "Job",
  schedule: "Schedule",
  notifier: "Notifier",
  notification_subscription: "Notification",
  execution_environment: "Execution environment",
  namespace: "Namespace",
  collection: "Collection",
  role: "Role",
  remote_source: "Remote source",
  settings: "Settings",
};
export const typeLabel = (t: string) => OBJECT_TYPES[t] ?? t;

const VERBS: Record<string, string> = {
  published: "Published",
  deprecated: "Deprecated",
  undeprecated: "No longer deprecated",
  version_deleted: "Version deleted",
  created: "Created",
  updated: "Changed",
  deleted: "Deleted",
  launched: "Launched",
  relaunched: "Relaunched",
  synced: "Synced",
  canceled: "Canceled",
  certificate_issued: "Certificate issued",
  started: "Started",
  stopped: "Stop requested",
  finished: "Finished",
  member_added: "Member added",
  member_removed: "Member removed",
};
const SESSION_VERBS: Record<string, string> = {
  created: "Signed in",
  ended: "Signed out",
  failed: "Sign-in failed",
};

/** "Changed", "Signed in", …: what happened, in words. */
export function actionLabel(action: string): string {
  const [type, verb = ""] = action.split(".", 2) as [string, string?];
  if (type === "session") return SESSION_VERBS[verb] ?? action;
  return VERBS[verb] ?? verb.replace(/_/g, " ");
}

/** Where an entry's object is shown in Glodrik, if it still has a page. */
export function objectLink(e: AuditEntry): string | null {
  if (!e.object_id || e.action.endsWith(".deleted")) return null;
  switch (e.object_type) {
    case "project":
      return `/projects/${e.object_id}`;
    case "execution_environment":
      return `/environments/${e.object_id}`;
    case "namespace":
      return `/library/namespaces/${e.object_id}`;
    case "collection":
      return `/library/collections/${e.object_id}`;
    case "role":
      return `/library/roles/${e.object_id}`;
    case "remote_source":
      return `/library/remote-sources/${e.object_id}`;
    case "inventory":
      return `/inventories/${e.object_id}`;
    case "host":
      return e.parent_id ? `/inventories/${e.parent_id}/hosts/${e.object_id}` : null;
    case "inventory_group":
      return e.parent_id ? `/inventories/${e.parent_id}/groups/${e.object_id}` : null;
    case "inventory_source":
      return e.parent_id ? `/inventories/${e.parent_id}?tab=sources` : null;
    case "job":
      return `/jobs/${e.object_id}`;
    case "schedule":
      return `/schedules/${e.object_id}/edit`;
    case "webhook_secret":
      return e.parent_id ? `/projects/${e.parent_id}?tab=permissions` : null;
    case "grant":
      return e.parent_type === "project" && e.parent_id
        ? `/projects/${e.parent_id}?tab=permissions`
        : null;
    default:
      return null;
  }
}

export const show = (v: unknown): string =>
  v === null || v === undefined || v === "" ? "–" : typeof v === "string" ? v : JSON.stringify(v);

/** One line about what changed: "description, branch", "Wrong username or password", "#1847". */
export function changeSummary(e: AuditEntry): string {
  const c = e.changes;
  if (typeof c.reason === "string") return c.reason.charAt(0).toUpperCase() + c.reason.slice(1);
  if (typeof c.user === "string") return c.user;
  if (typeof c.job === "number")
    return `#${c.job}${typeof c.trigger === "string" && c.trigger !== "manual" ? ` · ${c.trigger}` : ""}`;
  const keys = Object.keys(c);
  if (e.action.endsWith(".updated")) return keys.join(", ");
  return keys.length ? `${keys.length} field${keys.length === 1 ? "" : "s"}` : "";
}

/** Old and new value, or the value. */
export function isChange(v: unknown): v is { old: unknown; new: unknown } {
  return typeof v === "object" && v !== null && "old" in v && "new" in v;
}

/** A piece of a history sentence; strong ones are what matters (a role, a field). */
export type Part = { text: string; strong?: boolean };
const ROLE_WORDS: Record<string, string> = {
  viewer: "Viewer",
  use: "Use",
  operator: "Operator",
  tester: "Tester",
  editor: "Editor",
  admin: "Admin",
};
const TRIGGER_WORDS: Record<string, string> = {
  webhook: "on push",
  launch: "before a launch",
  relaunch: "again",
  schedule: "by a schedule",
  host_request: "by a host request",
};

/** The parts of a grant's name, "editor for group ops on project web": role and principal. */
function grantParts(name: string): { role: string; principal: string } {
  const m = name.match(/^(\w+) for (?:user |group |team )?(.+?) on \w+ .+$/);
  return m ? { role: ROLE_WORDS[m[1]!] ?? m[1]!, principal: m[2]! } : { role: "", principal: name };
}

/** One entry of an object's history as a sentence: "Linux operations granted Use", "Editor revoked from
 * linux-admins", "Changed description, branch" (the audit log page also names syncs: "Sync started on push"). owner: the object's own type, whose name needn't be repeated. */
export function historySentence(e: AuditEntry, owner: string): Part[] {
  const [type, verb = ""] = e.action.split(".", 2) as [string, string?];
  const c = e.changes;
  const b = (text: string): Part => ({ text, strong: true });
  if (type === "grant") {
    const { role, principal } = grantParts(e.object_name);
    const r = c.role as { old?: string; new?: string } | undefined;
    // Shared with a team (always Use): said as sharing.
    if (/ for team /.test(e.object_name)) {
      if (verb === "created") return [{ text: "Shared with team " }, b(principal)];
      if (verb === "deleted") return [{ text: "No longer shared with team " }, b(principal)];
    }
    if (verb === "created") return [{ text: `${principal} granted ` }, b(role)];
    if (verb === "deleted") return [b(role), { text: ` revoked from ${principal}` }];
    if (verb === "updated" && r?.old && r.new) {
      return [
        { text: `${principal} changed from ` },
        b(ROLE_WORDS[r.old] ?? r.old),
        { text: " to " },
        b(ROLE_WORDS[r.new] ?? r.new),
      ];
    }
  }
  if (type === "webhook_secret") {
    const n = c.name as { old?: string; new?: string } | undefined;
    if (verb === "created")
      return [{ text: "Webhook secret " }, b(e.object_name), { text: " made" }];
    if (verb === "deleted")
      return [{ text: "Webhook secret " }, b(e.object_name), { text: " removed" }];
    if (verb === "updated" && n?.old && n.new)
      return [{ text: "Webhook secret " }, b(n.old), { text: " renamed to " }, b(n.new)];
  }
  if (type === owner) {
    if (verb === "updated") return [{ text: "Changed " }, b(Object.keys(c).join(", "))];
    if (verb === "created") return [{ text: `${typeLabel(owner)} created` }];
    if (verb === "synced") {
      const how = typeof c.trigger === "string" ? TRIGGER_WORDS[c.trigger] : undefined;
      return [
        { text: `Sync started${how ? ` ${how}` : ""}` },
        ...(typeof c.branch === "string" ? [{ text: " of " }, b(c.branch)] : []),
      ];
    }
  }
  return [
    { text: `${actionLabel(e.action)} ${typeLabel(e.object_type).toLowerCase()} ` },
    b(e.object_name),
  ];
}

/** Running things: launches, syncs, cancels, certificates (the API's RUN_ACTIONS, routes.py). */
const RUN_ACTIONS = new Set([
  "template.launched",
  "job.relaunched",
  "project.synced",
  "inventory_source.synced",
  "job.canceled",
  "job.certificate_issued",
  "job.reported",
  "job.test_run",
]);

/** An entry's category, as the API counts it for the audit log's chart: a history entry's dot has its colour. */
export function auditCategory(
  e: Pick<AuditEntry, "action" | "object_type">,
): "configuration" | "access" | "authentication" | "runs" {
  if (e.action.startsWith("session.")) return "authentication";
  if (
    e.object_type === "grant" ||
    e.object_type === "webhook_secret" ||
    e.action.startsWith("user_group.member_")
  )
    return "access";
  return RUN_ACTIONS.has(e.action) ? "runs" : "configuration";
}

const EVENT_TITLES: Record<string, string> = {
  "grant.created": "Access granted",
  "grant.updated": "Access changed",
  "grant.deleted": "Access revoked",
  "user_group.member_added": "Member added",
  "user_group.member_removed": "Member removed",
  "session.created": "Signed in",
  "session.ended": "Signed out",
  "session.failed": "Sign-in failed",
  "template.launched": "Job launched",
  "job.relaunched": "Job relaunched",
  "job.canceled": "Job canceled",
  "job.certificate_issued": "Certificate issued",
  "project.synced": "Sync started",
  "inventory_source.synced": "Sync started",
  "settings.updated": "Settings changed",
  "host.facts_cleared": "Facts cleared",
};
const PLAIN_VERBS: Record<string, string> = {
  created: "created",
  updated: "updated",
  deleted: "deleted",
};

/** "Access granted", "Project updated", "Sign-in failed": an event's title. */
export function eventTitle(action: string): string {
  if (EVENT_TITLES[action]) return EVENT_TITLES[action]!;
  const [type, verb = ""] = action.split(".", 2) as [string, string?];
  return `${typeLabel(type)} ${PLAIN_VERBS[verb] ?? verb.replace(/_/g, " ")}`;
}

/** What an event is about, as a name and a kind: a grant is about its object ("Linux baseline", "Project"). */
export function eventResource(e: AuditEntry): { name: string; type: string } {
  if (e.object_type === "grant") {
    const m = e.object_name.match(/ on (\w+) (.+)$/);
    if (m) return { name: m[2]!, type: typeLabel(m[1]!) };
  }
  return { name: e.object_name, type: typeLabel(e.object_type) };
}

/** A list row's second line: what an event is about, or for sign-ins and sign-outs, from where (the user is the
 * actor already): "Web UI (Firefox 161 on Linux) · 10.0.0.5". */
export function eventSubline(e: AuditEntry): string {
  if (e.action.startsWith("session."))
    return [eventSource(e), e.source].filter((x) => x && x !== "–").join(" · ");
  const r = eventResource(e);
  return `${r.name} (${r.type})`;
}

/** Failed sign-ins failed; everything else recorded happened. */
export const eventFailed = (e: Pick<AuditEntry, "action">) => e.action.endsWith(".failed");

export const actorKind = (e: Pick<AuditEntry, "actor_type">) =>
  e.actor_type === "user" ? "User" : e.actor_type === "system" ? "System" : "Not signed in";

/** "Chrome 156 on Linux" from a user agent, or the start of it. */
export function clientName(ua: string | null): string {
  if (!ua) return "–";
  const os = /Windows/.test(ua)
    ? "Windows"
    : /Mac OS X|Macintosh/.test(ua)
      ? "macOS"
      : /Android/.test(ua)
        ? "Android"
        : /iPhone|iPad/.test(ua)
          ? "iOS"
          : /Linux/.test(ua)
            ? "Linux"
            : null;
  // Automation (Playwright, scripts) reads apart from a person's browser.
  const headless = /HeadlessChrome\/(\d+)/.exec(ua);
  if (headless) return `Headless Chrome ${headless[1]}${os ? ` on ${os}` : ""}`;
  const browser = ua.match(/(Edg|Firefox|Chrome|Safari)\/(\d+)/);
  if (!browser) return ua.length > 40 ? `${ua.slice(0, 39)}…` : ua;
  const name = (
    { Edg: "Edge", Firefox: "Firefox", Chrome: "Chrome", Safari: "Safari" } as Record<
      string,
      string
    >
  )[browser[1]!]!;
  return `${name} ${browser[2]}${os ? ` on ${os}` : ""}`;
}

/** "Web UI (Chrome 156 on Linux)", "API (curl/8.21.0)" or "Glodrik": where a request came from. */
export function eventSource(e: Pick<AuditEntry, "user_agent" | "actor_type">): string {
  if (!e.user_agent) return e.actor_type === "system" ? "Glodrik" : "–";
  return /Mozilla\//.test(e.user_agent)
    ? `Web UI (${clientName(e.user_agent)})`
    : `API (${clientName(e.user_agent)})`;
}

/** The change of an event as rows of before and after (null: there was or is none). */
export function eventChange(e: AuditEntry): {
  principal?: string;
  rows: { field: string; before: string | null; after: string | null }[];
} {
  const c = e.changes;
  const [type, verb = ""] = e.action.split(".", 2) as [string, string?];
  if (type === "grant") {
    const m = e.object_name.match(/^(\w+) for (?:user |group |team )?(.+?) on \w+ .+$/);
    const kind = e.object_name.match(/ for (user|group|team) /)?.[1];
    const kindLabel = { user: "User", group: "Group", team: "Team" }[kind ?? ""];
    const principal = m ? `${m[2]}${kindLabel ? ` (${kindLabel})` : ""}` : e.object_name;
    const role = (r: unknown) => (typeof r === "string" ? (ROLE_WORDS[r] ?? r) : null);
    const r = c.role as { old?: string; new?: string } | string | undefined;
    const none = "No direct access";
    if (verb === "updated" && isChange(r))
      return { principal, rows: [{ field: "Role", before: role(r.old), after: role(r.new) }] };
    const current = role(typeof r === "string" ? r : m?.[1]);
    return {
      principal,
      rows: [
        {
          field: "Role",
          before: verb === "created" ? none : current,
          after: verb === "deleted" ? none : current,
        },
      ],
    };
  }
  return {
    rows: Object.entries(c).map(([k, v]) =>
      isChange(v)
        ? { field: k, before: show(v.old), after: show(v.new) }
        : {
            field: k,
            before: verb === "deleted" ? show(v) : null,
            after: verb === "deleted" ? null : show(v),
          },
    ),
  };
}
