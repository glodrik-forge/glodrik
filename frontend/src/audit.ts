// Words for the audit log's entries (sindri-api's audit.py): the audit log page, an object's history and
// the user's own sign-ins use them.
import type { AuditEntry } from "./api";

export const OBJECT_TYPES: Record<string, string> = {
  organization: "Organization", team: "Team", user_group: "Group", grant: "Access", user: "User",
  credential: "Credential", gateway: "Gateway", inventory: "Inventory", host: "Host",
  inventory_group: "Inventory group", project: "Project", webhook_secret: "Webhook secret", folder: "Folder",
  template: "Template", worker: "Worker", job: "Job",
};
export const typeLabel = (t: string) => OBJECT_TYPES[t] ?? t;

const VERBS: Record<string, string> = {
  created: "Created", updated: "Changed", deleted: "Deleted", launched: "Launched", relaunched: "Relaunched",
  synced: "Synced", canceled: "Canceled", certificate_issued: "Certificate issued", member_added: "Member added",
  member_removed: "Member removed",
};
const SESSION_VERBS: Record<string, string> = { created: "Signed in", ended: "Signed out", failed: "Sign-in failed" };

/** "Changed", "Signed in", …: what happened, in words. */
export function actionLabel(action: string): string {
  const [type, verb = ""] = action.split(".", 2) as [string, string?];
  if (type === "session") return SESSION_VERBS[verb] ?? action;
  return VERBS[verb] ?? verb.replace(/_/g, " ");
}

/** Where an entry's object is shown in Sindri, if it still has a page. */
export function objectLink(e: AuditEntry): string | null {
  if (!e.object_id || e.action.endsWith(".deleted")) return null;
  switch (e.object_type) {
    case "project": return `/projects/${e.object_id}`;
    case "inventory": return `/inventories/${e.object_id}`;
    case "host": return e.parent_id ? `/inventories/${e.parent_id}/hosts/${e.object_id}` : null;
    case "inventory_group": return e.parent_id ? `/inventories/${e.parent_id}` : null;
    case "job": return `/jobs/${e.object_id}`;
    case "webhook_secret": return e.parent_id ? `/projects/${e.parent_id}?tab=permissions` : null;
    case "grant": return e.parent_type === "project" && e.parent_id ? `/projects/${e.parent_id}?tab=permissions` : null;
    default: return null;
  }
}

export const show = (v: unknown): string =>
  v === null || v === undefined || v === "" ? "–" : typeof v === "string" ? v : JSON.stringify(v);

/** One line about what changed: "description, branch", "Wrong username or password", "#1847". */
export function changeSummary(e: AuditEntry): string {
  const c = e.changes;
  if (typeof c.reason === "string") return c.reason.charAt(0).toUpperCase() + c.reason.slice(1);
  if (typeof c.user === "string") return c.user;
  if (typeof c.job === "number") return `#${c.job}${typeof c.trigger === "string" && c.trigger !== "manual" ? ` · ${c.trigger}` : ""}`;
  const keys = Object.keys(c);
  if (e.action.endsWith(".updated")) return keys.join(", ");
  return keys.length ? `${keys.length} field${keys.length === 1 ? "" : "s"}` : "";
}

/** Old and new value, or the value. */
export function isChange(v: unknown): v is { old: unknown; new: unknown } {
  return typeof v === "object" && v !== null && "old" in v && "new" in v;
}

