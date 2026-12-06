// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { SearchGroup } from "./api";
import { addHits, allLink, hitLink, matchingPages, morePlan, options, searchable } from "./search";

const hit = (id: string, name = id, parent_id: string | null = null) => ({
  id,
  name,
  detail: null,
  parent_id,
  type: null,
  number: null,
  time: null,
});

describe("search", () => {
  it("asks the API from two characters, or for a job number", () => {
    expect(searchable("a")).toBe(false);
    expect(searchable(" ab ")).toBe(true);
    expect(searchable("7")).toBe(true);
    expect(searchable("#7")).toBe(true);
    expect(searchable("#")).toBe(false);
  });

  it("links each kind to its page", () => {
    expect(hitLink("host", hit("h", "web", "inv"))).toBe("/inventories/inv/hosts/h");
    expect(hitLink("execution_environment", hit("e"))).toBe("/environments/e");
    expect(hitLink("credential", hit("c", "deploy key"))).toBe("/credentials/c");
    expect(hitLink("job", hit("j"))).toBe("/jobs/j");
    expect(hitLink("role", hit("r"))).toBe("/library/roles/r");
    expect(allLink("role", "web")).toBe("/library/roles?q=web");
    expect(allLink("template", " web ")).toBe("/templates?q=web");
    expect(allLink("host", "web")).toBeNull();
  });

  it("finds pages by the start of a word", () => {
    const pages = [
      { to: "/jobs", label: "Jobs" },
      { to: "/audit", label: "Audit log" },
      { to: "/users", label: "Users" },
    ];
    expect(matchingPages(pages, "log").map((p) => p.to)).toEqual(["/audit"]);
    expect(matchingPages(pages, "U").map((p) => p.to)).toEqual(["/users"]);
    expect(matchingPages(pages, " ")).toEqual([]);
  });

  it("orders the options: pages, then per kind the link to its list where it has one, and its hits", () => {
    const groups: SearchGroup[] = [
      { kind: "template", total: 3, hits: [hit("t1"), hit("t2")] },
      { kind: "host", total: 5, hits: [hit("h1", "h1", "i")] },
      { kind: "job", total: 1, hits: [hit("j1")] },
    ];
    expect(
      options([{ to: "/templates", label: "Templates" }], groups, "web").map((o) => o.key),
    ).toEqual([
      "page:/templates",
      "list:template",
      "template:t1",
      "template:t2",
      "host:h1",
      "list:job",
      "job:j1",
    ]);
  });

  it("adds more hits to one kind and leaves the others alone", () => {
    const before: SearchGroup[] = [
      { kind: "template", total: 4, hits: [hit("t1"), hit("t2"), hit("t3")] },
      { kind: "job", total: 46, hits: [hit("j1"), hit("j2"), hit("j3")] },
    ];
    // t3 again: something new ranked before it in the meantime.
    const more: SearchGroup[] = [{ kind: "template", total: 5, hits: [hit("t3"), hit("t4")] }];
    expect(addHits(before, more).map((g) => [g.kind, g.total, g.hits.map((h) => h.id)])).toEqual([
      ["template", 5, ["t1", "t2", "t3", "t4"]],
      ["job", 46, ["j1", "j2", "j3"]],
    ]);
    expect(addHits(before, [])).toEqual(before);
  });

  it("plans the next hits in the dialog's order, one request per kind", () => {
    const groups: SearchGroup[] = [
      { kind: "template", total: 4, hits: [hit("t1"), hit("t2"), hit("t3")] },
      { kind: "project", total: 1, hits: [hit("p1")] },
      { kind: "host", total: 30, hits: [hit("h1"), hit("h2"), hit("h3")] },
      { kind: "job", total: 46, hits: [hit("j1"), hit("j2"), hit("j3")] },
    ];
    expect(morePlan(groups, 10)).toEqual([
      { kind: "template", offset: 3, limit: 1 },
      { kind: "host", offset: 3, limit: 9 },
    ]);
    expect(morePlan(groups.slice(3), 10)).toEqual([{ kind: "job", offset: 3, limit: 10 }]);
    expect(morePlan(groups.slice(1, 2), 10)).toEqual([]); // all shown
  });
});
