// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { Folder } from "./api";
import {
  buildTree,
  inPlace,
  locationLabel,
  pathLabel,
  placeCounts,
  placeLabel,
  subtreeIds,
  TEAM,
  TOP,
} from "./tree";

const f = (id: string, name: string, parent: string | null, count = 0): Folder => ({
  id,
  team_id: "t",
  name,
  parent_id: parent,
  path: [],
  template_count: count,
  access: [],
});

const folders = [
  f("b", "beta", null, 1),
  f("a", "Alpha", null),
  f("a2", "item 10", "a", 2),
  f("a1", "item 9", "a", 3),
  f("a1x", "deep", "a1", 4),
];

describe("buildTree", () => {
  it("nests, sorts naturally and case-insensitively, and totals", () => {
    const tree = buildTree(folders);
    expect(tree.map((n) => n.folder.id)).toEqual(["a", "b"]);
    expect(tree[0].children.map((n) => n.folder.name)).toEqual(["item 9", "item 10"]);
    expect(tree[0].total).toBe(9);
    expect(tree[0].children[0].total).toBe(7);
  });

  it("puts folders with an unknown parent at the top", () => {
    expect(buildTree([f("x", "orphan", "gone")]).map((n) => n.folder.id)).toEqual(["x"]);
  });
});

it("subtreeIds", () => {
  expect([...subtreeIds(folders, "a")].sort()).toEqual(["a", "a1", "a1x", "a2"]);
  expect([...subtreeIds(folders, "b")]).toEqual(["b"]);
});

it("pathLabel", () => {
  expect(pathLabel([])).toBe("Top level");
  expect(pathLabel(["Linux", "Patching"])).toBe("Linux / Patching");
});

it("placeLabel", () => {
  expect(placeLabel("Linux", ["Patching"], true)).toBe("Linux / Patching");
  expect(placeLabel("Linux", ["Patching"], false)).toBe("Patching");
  expect(placeLabel("Linux", [], false)).toBe("Top level");
});

it("locationLabel", () => {
  expect(locationLabel("Linux", [])).toBe("Linux");
  expect(locationLabel("Linux", ["Patching", "Monthly"])).toBe("Linux / Patching / Monthly");
});

describe("places", () => {
  const map = new Map(folders.map((x) => [x.id, x]));
  const items = [
    { team_id: "t", folder_id: null },
    { team_id: "t", folder_id: "a" },
    { team_id: "t", folder_id: "a1x" },
    { team_id: "t", folder_id: "hidden" },
    { team_id: "u", folder_id: null },
  ];
  const ids = (place: string, sub: boolean) =>
    items.flatMap((x, i) => (inPlace(x, place, map, sub) ? [i] : []));

  it("takes a folder with or without its subfolders", () => {
    expect(ids("a", true)).toEqual([1, 2]);
    expect(ids("a", false)).toEqual([1]);
    expect(ids("a1", true)).toEqual([2]);
  });

  it("takes a team, its top level including what's in folders the user can't see", () => {
    expect(ids(TEAM + "t", true)).toEqual([0, 1, 2, 3]);
    expect(ids(TEAM + "t", false)).toEqual([0, 3]);
  });

  it("takes everything at the top, or without sub every team's top level", () => {
    expect(ids(TOP, true)).toEqual([0, 1, 2, 3, 4]);
    expect(ids(TOP, false)).toEqual([0, 3, 4]);
  });

  it("counts every place with its subfolders", () => {
    const c = placeCounts(items, map);
    expect([
      c.get(TOP),
      c.get(TEAM + "t"),
      c.get(TEAM + "u"),
      c.get("a"),
      c.get("a1"),
      c.get("b"),
    ]).toEqual([5, 4, 1, 2, 1, undefined]);
  });

  it("counts items that stand for several, and those of no team only at the top", () => {
    const c = placeCounts(
      [
        { team_id: "t", folder_id: "a1x", count: 3 },
        { team_id: null, folder_id: null, count: 2 },
      ],
      map,
    );
    expect([c.get(TOP), c.get(TEAM + "t"), c.get("a"), c.get("a1")]).toEqual([5, 3, 3, 3]);
  });
});
