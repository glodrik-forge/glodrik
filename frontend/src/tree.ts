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
  const nodes = new Map(folders.map((f) => [f.id, { folder: f, children: [], total: 0 } as FolderNode]));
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
export const locationLabel = (team: string, path: string[]) => [team, ...path].filter(Boolean).join(" / ");
