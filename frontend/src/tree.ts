// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import type { Folder } from "./api";

export interface FolderNode {
  folder: Folder;
  children: FolderNode[];
  /** Templates in this folder and all its subfolders. */
  total: number;
}

const byName = (a: FolderNode, b: FolderNode) =>
  a.folder.name.localeCompare(b.folder.name, undefined, { sensitivity: "base", numeric: true });

/** Builds the folder tree from the API's flat list. */
export function buildTree(folders: Folder[]): FolderNode[] {
  const nodes = new Map(
    folders.map((f) => [f.id, { folder: f, children: [], total: 0 } as FolderNode]),
  );
  const roots: FolderNode[] = [];
  for (const node of nodes.values()) {
    const parent = node.folder.parent_id ? nodes.get(node.folder.parent_id) : undefined;
    (parent ? parent.children : roots).push(node);
  }
  const finish = (n: FolderNode): number => {
    n.children.sort(byName);
    n.total = n.folder.template_count + n.children.reduce((sum, c) => sum + finish(c), 0);
    return n.total;
  };
  roots.sort(byName).forEach(finish);
  return roots;
}

/** The ids of a folder and all its subfolders. */
export function subtreeIds(folders: Folder[], id: string): Set<string> {
  const out = new Set([id]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const f of folders) {
      if (f.parent_id && out.has(f.parent_id) && !out.has(f.id)) {
        out.add(f.id);
        grew = true;
      }
    }
  }
  return out;
}

export const pathLabel = (path: string[]) => (path.length ? path.join(" / ") : "Top level");

/** A team and a folder path in it: "Linux", "Linux / Patching / Monthly". */
export const locationLabel = (team: string, path: string[]) =>
  [team, ...path].filter(Boolean).join(" / ");

/** A place as the user sees it: with its team ("Linux / Patching"), or without when teams are hidden
 * (src/teamsShown.ts): "Patching", and "Top level" for a team's top level. */
export const placeLabel = (team: string, path: string[], teams: boolean) =>
  teams ? locationLabel(team, path) : pathLabel(path);

/** A place in a tree of teams and folders: everything (TOP), a team ("team:<id>"), or a folder (its id). */
export const TOP = "top";
export const TEAM = "team:";

/** What scopes need of a template (or anything else filed in folders). */
export interface Filed {
  team_id: string | null;
  folder_id: string | null;
}

/** Whether item is in the place; with sub, also in its subfolders. An item in a folder the user can't see
 * counts as at its team's top level, as the tree shows such folders. TOP without sub is every team's top level
 * (what the root shows when teams are hidden). */
export function inPlace(
  item: Filed,
  place: string,
  folders: Map<string, Folder>,
  sub: boolean,
): boolean {
  const folder = item.folder_id && folders.has(item.folder_id) ? item.folder_id : null;
  if (place === TOP) return sub || folder === null;
  if (place.startsWith(TEAM))
    return item.team_id === place.slice(TEAM.length) && (sub || folder === null);
  if (!folder) return false;
  if (!sub) return folder === place;
  for (
    let f: Folder | undefined = folders.get(folder);
    f;
    f = f.parent_id ? folders.get(f.parent_id) : undefined
  ) {
    if (f.id === place) return true;
  }
  return false;
}

/** How many items each place holds, subfolders included: TOP, every team ("team:<id>") and every folder. An
 * item may stand for several (count), as the job runs' places do. */
export function placeCounts(
  items: (Filed & { count?: number })[],
  folders: Map<string, Folder>,
): Map<string, number> {
  const out = new Map<string, number>([[TOP, 0]]);
  for (const it of items) {
    const n = it.count ?? 1;
    const add = (k: string) => out.set(k, (out.get(k) ?? 0) + n);
    add(TOP);
    if (it.team_id) add(TEAM + it.team_id);
    for (
      let f = it.folder_id ? folders.get(it.folder_id) : undefined;
      f;
      f = f.parent_id ? folders.get(f.parent_id) : undefined
    )
      add(f.id);
  }
  return out;
}
