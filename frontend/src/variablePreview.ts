// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A variable preview's rows (pages/TemplateVariables.tsx): each play's variables, found by name, value, layer or file.
import type { PreviewPlay, PreviewVar, VarOrigin, VariablePreview } from "./api";

/** "site.yml:5", "group_vars/web.yml", or null for what has no file (the inventory, extra variables). */
export const fileOf = (o: VarOrigin) => (o.path ? (o.line ? `${o.path}:${o.line}` : o.path) : null);

export interface PreviewRow {
  name: string;
  v: PreviewVar;
}

/** A play's variables by name; with a query, those whose name, value, layer or file has it (any case), also a
 * value it replaced. */
export function previewRows(play: PreviewPlay, query: string): PreviewRow[] {
  const q = query.trim().toLowerCase();
  const has = (value: unknown, from: VarOrigin) =>
    JSON.stringify(value ?? null)
      .toLowerCase()
      .includes(q) ||
    from.layer.toLowerCase().includes(q) ||
    (fileOf(from) ?? "").toLowerCase().includes(q);
  return Object.entries(play.vars)
    .filter(
      ([name, v]) =>
        !q ||
        name.toLowerCase().includes(q) ||
        has(v.value, v.from) ||
        v.replaced.some((r) => has(r.value, r.from)),
    )
    .map(([name, v]) => ({ name, v }))
    .sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
}

/** Still being worked out: poll it. */
export const previewBusy = (p: VariablePreview | undefined) =>
  !!p && (p.status === "pending" || p.status === "running");

/** The credential or gateway the jobs give the host, as a reference: its id, name and kind (a credential's type,
 * for its icon), and where it comes from; known: whether it still exists (else its id is its name). */
export function connectionRef(
  p: VariablePreview,
  which: "credential" | "gateway",
): { id: string; name: string; kind: string; from: string; known: boolean } | null {
  const ref = p.result?.connection?.[which];
  if (!ref) return null;
  const found = p.refs[ref.id];
  return {
    id: ref.id,
    name: found?.name ?? ref.id,
    kind: found?.kind ?? which,
    from: ref.from,
    known: !!found,
  };
}
