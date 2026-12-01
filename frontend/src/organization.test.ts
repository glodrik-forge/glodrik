import { describe, expect, it } from "vitest";
import { countTiles, directoryGroups, memberLeaves, roleOf } from "./organization";

const summary = { templates: 3, folders: 1, projects: 2, inventories: 1, credentials: 4, environments: 1, notifiers: 0,
  teams: 2, groups: 1 };

describe("organization", () => {
  it("takes directory groups one per line or comma-separated, without blanks or repeats", () => {
    expect(directoryGroups(" linux-ops\n\n/it/dba, linux-ops\n")).toEqual(["linux-ops", "/it/dba"]);
    expect(directoryGroups("")).toEqual([]);
  });

  it("names the highest role", () => {
    expect(roleOf(["view", "use", "run", "edit", "admin"])).toBe("Admin");
    expect(roleOf(["view", "use"])).toBe("Use");
    expect(roleOf([])).toBeNull();
  });

  it("counts an organization's teams and groups, a team's objects only", () => {
    const org = countTiles(summary);
    expect(org.slice(0, 3).map((t) => [t.label, t.count, t.to])).toEqual([["Teams", 2, "?tab=teams"], ["Groups", 1, "?tab=groups"],
      ["Templates", 3, "/templates"]]);
    expect(countTiles(summary, true).map((t) => t.label)).not.toContain("Teams");
  });
});

describe("memberLeaves", () => {
  const group = (name: string) => ({ id: name, name, source: "local" });
  const role = { id: "r" } as never;
  it("names the groups and counts the own roles", () => {
    expect(memberLeaves({ groups: [group("ops")], roles: [] })).toBe("They leave the group ops.");
    expect(memberLeaves({ groups: [group("ops"), group("web")], roles: [role, role] }))
      .toBe("They leave the groups ops, web and lose their 2 own roles in the organization.");
    expect(memberLeaves({ groups: [], roles: [role] })).toBe("They lose their own role in the organization.");
  });
});
