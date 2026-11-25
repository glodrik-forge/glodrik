import { describe, expect, it } from "vitest";
import type { SearchGroup } from "./api";
import { allLink, hitLink, matchingPages, options, searchable } from "./search";

const hit = (id: string, name = id, parent_id: string | null = null) =>
  ({ id, name, detail: null, parent_id, type: null, number: null, time: null });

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
    expect(hitLink("credential", hit("c", "deploy key"))).toBe("/credentials?q=deploy%20key");
    expect(hitLink("job", hit("j"))).toBe("/jobs/j");
    expect(allLink("template", " web ")).toBe("/templates?q=web");
    expect(allLink("host", "web")).toBeNull();
  });

  it("finds pages by the start of a word", () => {
    const pages = [{ to: "/jobs", label: "Jobs" }, { to: "/audit", label: "Audit log" }, { to: "/users", label: "Users" }];
    expect(matchingPages(pages, "log").map((p) => p.to)).toEqual(["/audit"]);
    expect(matchingPages(pages, "U").map((p) => p.to)).toEqual(["/users"]);
    expect(matchingPages(pages, " ")).toEqual([]);
  });

  it("orders the options: pages, hits, then view all where there are more", () => {
    const groups: SearchGroup[] = [
      { kind: "template", total: 3, hits: [hit("t1"), hit("t2")] },
      { kind: "host", total: 5, hits: [hit("h1", "h1", "i")] },
      { kind: "job", total: 1, hits: [hit("j1")] },
    ];
    expect(options([{ to: "/templates", label: "Templates" }], groups, "web").map((o) => o.key))
      .toEqual(["page:/templates", "template:t1", "template:t2", "all:template", "host:h1", "job:j1"]);
  });
});
