// The tree of teams and their folders beside a list (templates, later jobs): a root for everything, the teams, their
// folders with counts that include subfolders, a filter, and "Hide folders" to give the list the room. The page
// keeps the selected place (src/tree.ts: TOP, "team:<id>" or a folder id) and whether the tree is hidden. With
// "Show teams" off (src/teamsShown.ts) every team's folders hang from the root, which then also stands for the
// teams' top levels; folders of the same name in two teams just show twice.
import { useMemo, useState } from "react";
import { Button, SearchInput, Switch, Title, TreeView, type TreeViewDataItem } from "@patternfly/react-core";
import AngleDoubleLeftIcon from "@patternfly/react-icons/dist/esm/icons/angle-double-left-icon";
import AngleDoubleRightIcon from "@patternfly/react-icons/dist/esm/icons/angle-double-right-icon";
import FolderIcon from "@patternfly/react-icons/dist/esm/icons/folder-icon";
import FolderOpenIcon from "@patternfly/react-icons/dist/esm/icons/folder-open-icon";
import LayerGroupIcon from "@patternfly/react-icons/dist/esm/icons/layer-group-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import type { Folder } from "../api";
import { setTeamsShown, useTeamsShown } from "../teamsShown";
import { buildTree, TEAM, TOP, type FolderNode } from "../tree";

const STORE = "glodrik.folders.hidden";

/** Whether the tree is hidden, remembered in this browser for every page with a tree. */
export function useTreeHidden(): [boolean, (hidden: boolean) => void] {
  const [hidden, setHidden] = useState(() => {
    try { return localStorage.getItem(STORE) === "1"; } catch { return false; }
  });
  const set = (h: boolean) => {
    setHidden(h);
    try { localStorage.setItem(STORE, h ? "1" : "0"); } catch { /* the choice just isn't remembered */ }
  };
  return [hidden, set];
}

/** The button that brings a hidden tree back, for the list's header. */
export function ShowFoldersButton({ onShow }: { onShow: () => void }) {
  return <Button variant="link" isInline icon={<AngleDoubleRightIcon />} onClick={onShow}>Show folders</Button>;
}

export function FolderTree({ rootLabel, teams, folders, counts, selected, onSelect, onHide }: {
  /** The root, e.g. "All templates". */
  rootLabel: string;
  teams: { id: string; label: string }[];
  folders: Folder[];
  /** Items per place, subfolders included (src/tree.ts: placeCounts). */
  counts: Map<string, number>;
  selected: string;
  onSelect: (place: string) => void;
  onHide: () => void;
}) {
  const [find, setFind] = useState("");
  const showTeams = useTeamsShown();
  const byId = useMemo(() => new Map(folders.map((f) => [f.id, f])), [folders]);
  const items = useMemo(() => {
    const needle = find.trim().toLowerCase();
    // The path to the selected place is open; while filtering, everything that matches is.
    const open = new Set<string>();
    const sel = byId.get(selected);
    if (sel) {
      open.add(TEAM + sel.team_id);
      for (let f: Folder | undefined = sel; f; f = f.parent_id ? byId.get(f.parent_id) : undefined) open.add(f.id);
    } else if (selected.startsWith(TEAM)) open.add(selected);
    const folderItems = (nodes: FolderNode[]): TreeViewDataItem[] => nodes.flatMap((n) => {
      const children = folderItems(n.children);
      const hit = !needle || n.folder.name.toLowerCase().includes(needle);
      if (!hit && !children.length) return [];
      return [{
        id: n.folder.id, name: n.folder.name, icon: <FolderIcon />, expandedIcon: <FolderOpenIcon />,
        hasBadge: true, customBadgeContent: counts.get(n.folder.id) ?? 0,
        defaultExpanded: !!needle || open.has(n.folder.id),
        children: children.length ? children : undefined,
      }];
    });
    const teamItems = !showTeams ? folderItems(buildTree(folders)) : teams.flatMap((t) => {
      const children = folderItems(buildTree(folders.filter((f) => f.team_id === t.id)));
      if (needle && !t.label.toLowerCase().includes(needle) && !children.length) return [];
      return [{
        id: TEAM + t.id, name: t.label, icon: <UsersIcon />, hasBadge: true,
        customBadgeContent: counts.get(TEAM + t.id) ?? 0, defaultExpanded: !!needle || open.has(TEAM + t.id),
        children: children.length ? children : undefined,
      }];
    });
    return [{
      id: TOP, name: rootLabel, icon: <LayerGroupIcon />, hasBadge: true, customBadgeContent: counts.get(TOP) ?? 0,
    }, ...teamItems] as TreeViewDataItem[];
  }, [find, folders, teams, counts, selected, byId, rootLabel, showTeams]);
  const find_ = (list: TreeViewDataItem[]): TreeViewDataItem | undefined => {
    for (const i of list) {
      if (i.id === selected) return i;
      const hit = i.children && find_(i.children);
      if (hit) return hit;
    }
  };
  const active = find_(items);
  return (
    <section className="glodrik-panel glodrik-folder-tree" aria-label="Folders">
      <header className="glodrik-folder-tree-head">
        <Title headingLevel="h2" size="lg">Folders</Title>
        <Button variant="link" isInline size="sm" icon={<AngleDoubleLeftIcon />} onClick={onHide}>Hide folders</Button>
      </header>
      <SearchInput aria-label="Find a folder" placeholder="Find folder…" value={find}
        onChange={(_e, v) => setFind(v)} onClear={() => setFind("")} />
      {/* Remounted while filtering, so the expansion follows the filter; otherwise what the user opened stays open. */}
      <TreeView key={find ? `find:${find}` : "tree"} aria-label="Folders" data={items} hasBadges
        activeItems={active ? [active] : []}
        onSelect={(_e, item) => item.id && onSelect(item.id)} />
      {find && items.length === 1 && <p className="glodrik-muted glodrik-small">No folder matches.</p>}
      <div className="glodrik-folder-tree-foot">
        <Switch id="folder-tree-teams" label="Show teams" isChecked={showTeams} onChange={(_e, on) => setTeamsShown(on)} />
      </div>
    </section>
  );
}
