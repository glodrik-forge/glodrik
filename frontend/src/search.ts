// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The search dialog's logic (components/SearchDialog.tsx, docs: design/search.md): where a hit leads, the
 * kinds' names, the pages whose name matches, and the options the arrow keys move through. */
import type { SearchGroup, SearchHit, SearchKind } from "./api";

export const SEARCH_MIN = 2; // as the API's MIN_LENGTH; shorter: only a job number
export const JOB_NUMBER = /^#?\d+$/;

export const KIND_LABELS: Record<SearchKind, string> = {
  template: "Templates",
  project: "Projects",
  inventory: "Inventories",
  host: "Hosts",
  credential: "Credentials",
  execution_environment: "Environments",
  namespace: "Namespaces",
  collection: "Collections",
  role: "Roles",
  job: "Jobs",
};

/** Whether a query goes to the API. */
export function searchable(q: string): boolean {
  const t = q.trim();
  return t.length >= SEARCH_MIN || JOB_NUMBER.test(t);
}

/** Where a hit opens. Credentials have no page of their own: their list, found by name. */
export function hitLink(kind: SearchKind, hit: SearchHit): string {
  switch (kind) {
    case "template":
      return `/templates/${hit.id}`;
    case "project":
      return `/projects/${hit.id}`;
    case "inventory":
      return `/inventories/${hit.id}`;
    case "host":
      return `/inventories/${hit.parent_id}/hosts/${hit.id}`;
    case "credential":
      return `/credentials/${hit.id}`;
    case "execution_environment":
      return `/environments/${hit.id}`;
    case "namespace":
      return `/library/namespaces/${hit.id}`;
    case "collection":
      return `/library/collections/${hit.id}`;
    case "role":
      return `/library/roles/${hit.id}`;
    case "job":
      return `/jobs/${hit.id}`;
  }
}

/** The list with all of a kind's hits, where the list can search (null: no such list). */
export function allLink(kind: SearchKind, q: string): string | null {
  const page = {
    template: "/templates",
    project: "/projects",
    inventory: "/inventories",
    credential: "/credentials",
    collection: "/library/collections",
    role: "/library/roles",
    job: "/jobs",
  }[kind as string];
  return page ? `${page}?q=${encodeURIComponent(q.trim())}` : null;
}

export interface Page {
  to: string;
  label: string;
  icon?: React.ReactNode;
}

/** The pages (navigation entries) whose name matches q: at the start of a word, case-insensitive. */
export function matchingPages(pages: Page[], q: string): Page[] {
  const k = q.trim().toLowerCase();
  if (!k) return [];
  return pages.filter(
    (p) =>
      p.label
        .toLowerCase()
        .split(/\s+/)
        .some((w) => w.startsWith(k)) || p.label.toLowerCase().startsWith(k),
  );
}

/** Every option in the dialog's visual order, for the arrow keys: pages, then per kind the link to its list
 * (where it has one) and its hits. */
export interface Option {
  key: string;
  to: string;
}
export function options(pages: Page[], groups: SearchGroup[], q: string): Option[] {
  const out: Option[] = pages.map((p) => ({ key: `page:${p.to}`, to: p.to }));
  for (const g of groups) {
    const list = allLink(g.kind, q);
    if (list) out.push({ key: `list:${g.kind}`, to: list });
    for (const h of g.hits) out.push({ key: `${g.kind}:${h.id}`, to: hitLink(g.kind, h) });
  }
  return out;
}

/** More hits of a kind ("Show more": the API's kind and offset) added to the groups so far. Other kinds stay as
 * they are, a hit already there isn't added again, and the kind's total is the newer one. */
export function addHits(groups: SearchGroup[], more: SearchGroup[]): SearchGroup[] {
  return groups.map((group) => {
    const page = more.find(({ kind }) => kind === group.kind);
    if (!page) return group;
    const known = new Set(group.hits.map(({ id }) => id));
    return {
      ...group,
      total: page.total,
      hits: [...group.hits, ...page.hits.filter(({ id }) => !known.has(id))],
    };
  });
}

/** What "Show more" asks the API for: the next n hits not shown yet, in the dialog's order (a kind's rest before
 * the next kind's), as one request per kind. With one kind chosen, groups is just that kind. */
export interface MoreRequest {
  kind: SearchKind;
  offset: number;
  limit: number;
}
export function morePlan(groups: SearchGroup[], n: number): MoreRequest[] {
  const plan: MoreRequest[] = [];
  for (const g of groups) {
    if (n <= 0) break;
    const limit = Math.min(n, g.total - g.hits.length);
    if (limit > 0) plan.push({ kind: g.kind, offset: g.hits.length, limit });
    n -= Math.max(limit, 0);
  }
  return plan;
}
