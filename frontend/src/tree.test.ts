import { describe, expect, it } from "vitest";
import type { Folder } from "./api";
import { buildTree, locationLabel, pathLabel, subtreeIds } from "./tree";

const f = (id: string, name: string, parent: string | null, count = 0): Folder => ({
  id, team_id: "t", name, parent_id: parent, path: [], template_count: count, access: [],
});

const folders = [f("b", "beta", null, 1), f("a", "Alpha", null), f("a2", "item 10", "a", 2), f("a1", "item 9", "a", 3),
  f("a1x", "deep", "a1", 4)];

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

it("locationLabel", () => {
  expect(locationLabel("Linux", [])).toBe("Linux");
  expect(locationLabel("Linux", ["Patching", "Monthly"])).toBe("Linux / Patching / Monthly");
});
