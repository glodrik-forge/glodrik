/** The search dialog's logic (components/SearchDialog.tsx, docs: design/search.md): where a hit leads, the
 * kinds' names, the pages whose name matches, and the options the arrow keys move through. */
import type { SearchGroup, SearchHit, SearchKind } from "./api";

export const SEARCH_MIN = 2; // as the API's MIN_LENGTH; shorter: only a job number
export const JOB_NUMBER = /^#?\d+$/;

export const KIND_LABELS: Record<SearchKind, string> = {
  template: "Templates", project: "Projects", inventory: "Inventories", host: "Hosts", credential: "Credentials",
  execution_environment: "Environments", job: "Jobs",
};

/** Whether a query goes to the API. */
export function searchable(q: string): boolean {
  const t = q.trim();
  return t.length >= SEARCH_MIN || JOB_NUMBER.test(t);
}

/** Where a hit opens. Credentials have no page of their own: their list, found by name. */
export function hitLink(kind: SearchKind, hit: SearchHit): string {
  switch (kind) {
    case "template": return `/templates/${hit.id}`;
    case "project": return `/projects/${hit.id}`;
    case "inventory": return `/inventories/${hit.id}`;
    case "host": return `/inventories/${hit.parent_id}/hosts/${hit.id}`;
    case "credential": return `/credentials?q=${encodeURIComponent(hit.name)}`;
    case "execution_environment": return `/environments/${hit.id}`;
    case "job": return `/jobs/${hit.id}`;
  }
}

/** The list with all of a kind's hits, where the list can search (null: no such list). */
export function allLink(kind: SearchKind, q: string): string | null {
  const page = { template: "/templates", project: "/projects", inventory: "/inventories", credential: "/credentials",
    job: "/jobs" }[kind as string];
  return page ? `${page}?q=${encodeURIComponent(q.trim())}` : null;
}

export interface Page { to: string; label: string }

/** The pages (navigation entries) whose name matches q: at the start of a word, case-insensitive. */
export function matchingPages(pages: Page[], q: string): Page[] {
  const k = q.trim().toLowerCase();
  if (!k) return [];
  return pages.filter((p) => p.label.toLowerCase().split(/\s+/).some((w) => w.startsWith(k))
    || p.label.toLowerCase().startsWith(k));
}

/** Every option in the dialog's order (pages, then each kind's hits, then its "view all"), for the arrow keys. */
export interface Option { key: string; to: string }
export function options(pages: Page[], groups: SearchGroup[], q: string): Option[] {
  const out: Option[] = pages.map((p) => ({ key: `page:${p.to}`, to: p.to }));
  for (const g of groups) {
    for (const h of g.hits) out.push({ key: `${g.kind}:${h.id}`, to: hitLink(g.kind, h) });
    const all = allLink(g.kind, q);
    if (all && g.total > g.hits.length) out.push({ key: `all:${g.kind}`, to: all });
  }
  return out;
}
