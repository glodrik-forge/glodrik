// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The tree of teams and their folders beside a list (templates, jobs): a root for everything, the teams, their
// folders with counts that include subfolders, a filter, and Hide to give the list the room. The page keeps the
// selected place (src/tree.ts: TOP, "team:<id>" or a folder id) and whether the tree is hidden. With "Show teams"
// off (src/teamsShown.ts, the switch at the pane's bottom) every team's folders hang from the root, which then also stands
// for the teams' top levels; folders of the same name in two teams just show twice.
//
// As an explorer pane (Templates, mockup of 2026-11-28): beside the list in one panel, a divider between them that
// changes the pane's width. Hidden or shown, its width and the folders opened are remembered in this browser.

import {
  Button,
  SearchInput,
  Switch,
  Title,
  TreeView,
  type TreeViewDataItem,
} from "@patternfly/react-core";
import AngleDoubleLeftIcon from "@patternfly/react-icons/dist/esm/icons/angle-double-left-icon";
import FolderIcon from "@patternfly/react-icons/dist/esm/icons/folder-icon";
import FolderOpenIcon from "@patternfly/react-icons/dist/esm/icons/folder-open-icon";
import LayerGroupIcon from "@patternfly/react-icons/dist/esm/icons/layer-group-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Folder } from "../api";
import { toneClass } from "../kindIcons";
import { setTeamsShown, useTeamsShown } from "../teamsShown";
import { buildTree, type FolderNode, TEAM, TOP } from "../tree";

const HIDDEN = "glodrik.folders.hidden";
const WIDTH = "glodrik.folders.width";
const OPEN = "glodrik.folders.open";
const MIN_WIDTH = 220,
  MAX_WIDTH = 480,
  DEFAULT_WIDTH = 280;

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function write(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* just not remembered */
  }
}

/** Whether the tree is hidden, remembered in this browser for every page with a tree. */
export function useTreeHidden(): [boolean, (hidden: boolean) => void] {
  const [hidden, setHidden] = useState(() => read(HIDDEN) === "1");
  return [
    hidden,
    (h: boolean) => {
      setHidden(h);
      write(HIDDEN, h ? "1" : "0");
    },
  ];
}

/** The pane's width in pixels, remembered in this browser. */
export function useTreeWidth(): [number, (w: number) => void] {
  const [width, setWidth] = useState(() => {
    const w = Number(read(WIDTH));
    return w >= MIN_WIDTH && w <= MAX_WIDTH ? w : DEFAULT_WIDTH;
  });
  return [
    width,
    (w: number) => {
      const clamped = Math.round(Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, w)));
      setWidth(clamped);
      write(WIDTH, String(clamped));
    },
  ];
}

/** The divider between the pane and the list: dragged, or moved with the arrow keys, it changes the pane's width. */
export function TreeDivider({ width, onWidth }: { width: number; onWidth: (w: number) => void }) {
  const start = useRef<{ x: number; width: number } | null>(null);
  useEffect(() => {
    const move = (e: PointerEvent) => {
      if (start.current) onWidth(start.current.width + e.clientX - start.current.x);
    };
    const up = () => {
      start.current = null;
      document.body.classList.remove("glodrik-resizing");
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
  }, [onWidth]);
  return (
    <div
      className="glodrik-explorer-divider"
      role="separator"
      aria-orientation="vertical"
      aria-label="Folders width"
      aria-valuenow={width}
      aria-valuemin={MIN_WIDTH}
      aria-valuemax={MAX_WIDTH}
      tabIndex={0}
      onPointerDown={(e) => {
        e.preventDefault();
        start.current = { x: e.clientX, width };
        document.body.classList.add("glodrik-resizing");
      }}
      onKeyDown={(e) => {
        if (e.key === "ArrowLeft") {
          e.preventDefault();
          onWidth(width - 16);
        }
        if (e.key === "ArrowRight") {
          e.preventDefault();
          onWidth(width + 16);
        }
      }}
    />
  );
}

/** The button that brings a hidden tree back, beside the list's search. */
export function ShowFoldersButton({ onShow }: { onShow: () => void }) {
  return (
    <Button
      variant="secondary"
      icon={<FolderIcon className={toneClass("automation")} />}
      onClick={onShow}
    >
      Folders
    </Button>
  );
}

/** The folders opened, remembered in this browser (the path to the selected place opens anyway). */
function useOpened(): [Set<string>, (id: string, open: boolean) => void] {
  const [opened, setOpened] = useState<Set<string>>(() => {
    try {
      return new Set(JSON.parse(read(OPEN) ?? "[]") as string[]);
    } catch {
      return new Set();
    }
  });
  return [
    opened,
    (id, open) =>
      setOpened((old) => {
        const next = new Set(old);
        if (open) next.add(id);
        else next.delete(id);
        write(OPEN, JSON.stringify([...next]));
        return next;
      }),
  ];
}

export function FolderTree({
  rootLabel,
  teams,
  folders,
  counts,
  selected,
  onSelect,
  onHide,
  framed = true,
}: {
  /** The root, e.g. "All templates". */
  rootLabel: string;
  teams: { id: string; label: string }[];
  folders: Folder[];
  /** Items per place, subfolders included (src/tree.ts: placeCounts). */
  counts: Map<string, number>;
  selected: string;
  onSelect: (place: string) => void;
  onHide: () => void;
  /** A panel of its own (Jobs); false: a pane of the page's explorer panel (Templates). */
  framed?: boolean;
}) {
  const [find, setFind] = useState("");
  const showTeams = useTeamsShown();
  const [opened, setOpen] = useOpened();
  const byId = useMemo(() => new Map(folders.map((f) => [f.id, f])), [folders]);
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  const items = useMemo(() => {
    const needle = find.trim().toLowerCase();
    // The path to the selected place is open, and what the user opened; while filtering, everything that matches.
    const open = new Set<string>(opened);
    const sel = byId.get(selected);
    if (sel) {
      open.add(TEAM + sel.team_id);
      for (let f: Folder | undefined = sel; f; f = f.parent_id ? byId.get(f.parent_id) : undefined)
        open.add(f.id);
    } else if (selected.startsWith(TEAM)) open.add(selected);
    const count = (id: string) => counts.get(id) ?? 0;
    const folderItems = (nodes: FolderNode[]): TreeViewDataItem[] =>
      nodes.flatMap((n) => {
        const children = folderItems(n.children);
        const hit = !needle || n.folder.name.toLowerCase().includes(needle);
        if (!hit && !children.length) return [];
        return [
          {
            id: n.folder.id,
            name: n.folder.name,
            icon: <FolderIcon className={toneClass("automation")} />,
            expandedIcon: <FolderOpenIcon className={toneClass("automation")} />,
            action: <span className="glodrik-tree-count">{count(n.folder.id)}</span>,
            defaultExpanded: !!needle || open.has(n.folder.id),
            children: children.length ? children : undefined,
          },
        ];
      });
    const teamItems = !showTeams
      ? folderItems(buildTree(folders))
      : teams.flatMap((t) => {
          const children = folderItems(buildTree(folders.filter((f) => f.team_id === t.id)));
          if (needle && !t.label.toLowerCase().includes(needle) && !children.length) return [];
          return [
            {
              id: TEAM + t.id,
              name: t.label,
              icon: <UsersIcon className="glodrik-tree-team" />,
              action: <span className="glodrik-tree-count">{count(TEAM + t.id)}</span>,
              defaultExpanded: !!needle || open.has(TEAM + t.id),
              children: children.length ? children : undefined,
            },
          ];
        });
    return [
      {
        id: TOP,
        name: rootLabel,
        icon: <LayerGroupIcon className={toneClass("automation")} />,
        action: <span className="glodrik-tree-count">{count(TOP)}</span>,
      },
      ...teamItems,
    ] as TreeViewDataItem[];
    // `opened` only seeds the expansion: the TreeView keeps it itself afterwards.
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
    <section
      className={`glodrik-folder-tree${framed ? " glodrik-panel" : ""}`}
      aria-label="Folders"
    >
      <header className="glodrik-folder-tree-head">
        <Title headingLevel="h2" size="xl" className="glodrik-folder-tree-title">
          <FolderIcon className={toneClass("automation")} aria-hidden /> Folders
        </Title>
        <Button
          variant="secondary"
          size="sm"
          icon={<AngleDoubleLeftIcon />}
          onClick={onHide}
          aria-label="Hide folders"
        >
          Hide
        </Button>
      </header>
      <SearchInput
        aria-label="Find a folder"
        placeholder="Find folder…"
        value={find}
        onChange={(_e, v) => setFind(v)}
        onClear={() => setFind("")}
      />
      {/* Remounted while filtering, so the expansion follows the filter; otherwise what the user opened stays open. */}
      <TreeView
        key={find ? `find:${find}` : "tree"}
        aria-label="Folders"
        data={items}
        className="glodrik-tree"
        hasSelectableNodes
        activeItems={active ? [active] : []}
        onExpand={(_e, item) => {
          if (!find && item.id) setOpen(item.id, true);
        }}
        onCollapse={(_e, item) => {
          if (!find && item.id) setOpen(item.id, false);
        }}
        onSelect={(_e, item) => item.id && onSelect(item.id)}
      />
      {find && items.length === 1 && <p className="glodrik-muted">No folder matches.</p>}
      <div className="glodrik-folder-tree-foot">
        <Switch
          id="folder-tree-teams"
          label="Show teams"
          isChecked={showTeams}
          onChange={(_e, on) => setTeamsShown(on)}
        />
      </div>
    </section>
  );
}
