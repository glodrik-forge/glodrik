// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import { describe, expect, it } from "vitest";
import type { RunOptions } from "./api";
import {
  checkTag,
  joinTags,
  optionsText,
  playbookTags,
  runOptionsText,
  splitTags,
} from "./runOptions";

const DEFAULTS: RunOptions = {
  job_tags: "",
  skip_tags: "",
  check_mode: false,
  diff_mode: false,
  verbosity: 0,
  forks: 0,
  start_at_task: "",
  force_handlers: false,
  become: false,
};

describe("tags", () => {
  it("splits and joins the API's comma-separated tags", () => {
    expect(splitTags("web, db,,")).toEqual(["web", "db"]);
    expect(splitTags("")).toEqual([]);
    expect(joinTags(["web", "db"])).toBe("web,db");
  });

  it("takes one tag per entry", () => {
    expect(checkTag("web")).toBeNull();
    expect(checkTag("web,db")).toMatch(/commas/);
    expect(checkTag("web db")).toMatch(/spaces/);
  });

  it("offers the tags the sync listed for the playbook", () => {
    const playbooks = [
      {
        path: "site.yml",
        name: null,
        tags: [
          { play: "web", tags: ["web", "packages"] },
          { play: "db", tags: ["db", "packages"] },
        ],
      },
      { path: "other.yml", name: null, tags_error: "syntax error" },
    ];
    expect(playbookTags(playbooks, "site.yml")).toEqual(["db", "packages", "web"]);
    expect(playbookTags(playbooks, "other.yml")).toEqual([]);
    expect(playbookTags(undefined, "site.yml")).toEqual([]);
  });
});

describe("optionsText", () => {
  it("is empty with Ansible's defaults", () => {
    expect(runOptionsText(DEFAULTS)).toBe("");
  });

  it("names what differs from them, in one line", () => {
    expect(
      runOptionsText({
        ...DEFAULTS,
        job_tags: "web,db",
        skip_tags: "slow",
        check_mode: true,
        diff_mode: true,
        verbosity: 3,
        forks: 20,
        start_at_task: "Install packages",
        force_handlers: true,
        become: true,
      }),
    ).toBe(
      "check · diff · tags: web, db, not slow · -vvv · 20 forks · start at “Install packages” · force handlers · become",
    );
  });

  it("reads an external run's facts the same way", () => {
    expect(optionsText({ check_mode: true, tags: ["web"], skip_tags: ["slow"] })).toBe(
      "check · tags: web, not slow",
    );
  });
});
