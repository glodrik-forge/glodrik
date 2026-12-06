// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { CollectionVersion } from "./api";
import {
  ansibleCfg,
  collectionsText,
  compareVersions,
  defaultVersion,
  libraryCapacity,
  libraryUrl,
  parseCollections,
  requirementsYml,
  sourceText,
} from "./library";

const v = (version: string, state: CollectionVersion["state"] = "ok") =>
  ({ version, state, source: "upload", published_by: "alice" }) as CollectionVersion;

describe("library", () => {
  it("orders semantic versions", () => {
    const sorted = ["1.10.0", "1.2.0", "1.0.0", "1.0.0-rc.1", "1.0.0-beta.2", "1.0.0-beta.10"].sort(
      compareVersions,
    );
    expect(sorted).toEqual([
      "1.0.0-beta.2",
      "1.0.0-beta.10",
      "1.0.0-rc.1",
      "1.0.0",
      "1.2.0",
      "1.10.0",
    ]);
  });

  it("shows the highest imported version first", () => {
    expect(defaultVersion([v("1.0.0"), v("2.0.0", "failed"), v("1.5.0")])?.version).toBe("1.5.0");
    expect(defaultVersion([v("0.1.0", "importing")])?.version).toBe("0.1.0");
    expect(defaultVersion([])).toBeUndefined();
  });

  it("builds what to copy", () => {
    const url = libraryUrl("https://glodrik.example.com/", "Acme Corp");
    expect(url).toBe("https://glodrik.example.com/api/library/Acme%20Corp/");
    expect(ansibleCfg(url)).toContain("server_list = glodrik\n");
    expect(requirementsYml([{ name: "acme.tools", version: "1.2.0" }])).toBe(
      '---\ncollections:\n  - name: acme.tools\n    version: "1.2.0"\n',
    );
  });

  it("reads remote sources' collections line by line", () => {
    const text = "community.general >=8.0, <10\n\n# a comment\nacme";
    const { collections, bad } = parseCollections(text);
    expect(bad).toBeNull();
    expect(collections).toEqual([
      { name: "community.general", version: ">=8.0,<10" },
      { name: "acme", version: null },
    ]);
    expect(collectionsText(collections)).toBe("community.general >=8.0,<10\nacme");
    expect(parseCollections("Community.General").bad).toBe("Community.General");
  });

  it("says where a version came from", () => {
    expect(sourceText(v("1.0.0"))).toBe("Uploaded by alice");
    expect(sourceText({ ...v("1.0.0"), source: "sync", remote_source_name: "Galaxy" })).toBe(
      "Synced from Galaxy",
    );
  });
});

describe("namespace links", () => {
  it("reads a line per link", async () => {
    const { linksText, parseLinks } = await import("./library");
    const { links, bad } = parseLinks(
      "Issue tracker https://git.example.com/issues\n\nDocs https://docs.example.com",
    );
    expect(bad).toBeNull();
    expect(links).toEqual([
      { name: "Issue tracker", url: "https://git.example.com/issues" },
      { name: "Docs", url: "https://docs.example.com" },
    ]);
    expect(linksText(links)).toBe(
      "Issue tracker https://git.example.com/issues\nDocs https://docs.example.com",
    );
    expect(parseLinks("https://x.example.com").bad).toBe("https://x.example.com");
  });
});

describe("libraryCapacity", () => {
  it("works it out from the CPUs as the worker does", () => {
    expect(libraryCapacity(1, null, null)).toEqual({ jobs: 1, threads: 1 });
    expect(libraryCapacity(8, null, null)).toEqual({ jobs: 2, threads: 4 });
    expect(libraryCapacity(16, null, null)).toEqual({ jobs: 4, threads: 4 });
    expect(libraryCapacity(8, 1, null)).toEqual({ jobs: 1, threads: 8 });
    expect(libraryCapacity(8, 3, 2)).toEqual({ jobs: 3, threads: 2 });
  });
});
