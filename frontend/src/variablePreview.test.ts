// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { PreviewPlay, VariablePreview } from "./api";
import { connectionRef, fileOf, previewBusy, previewRows } from "./variablePreview";

const play: PreviewPlay = {
  name: "Web",
  hosts: "web",
  applies: true,
  error: null,
  vars: {
    port: {
      value: 83,
      templated: false,
      from: { layer: "play vars_files: vars/common.yml", path: "vars/common.yml", line: 2 },
      replaced: [
        {
          value: 81,
          from: { layer: "playbook group_vars/web", path: "group_vars/web.yml", line: 1 },
        },
      ],
    },
    deploy_env: {
      value: "prod",
      templated: false,
      from: { layer: "extra vars", path: null, line: null },
      replaced: [],
    },
    api_token: {
      value: { __ansible_vault: "$ANSIBLE_VAULT" },
      templated: false,
      from: { layer: "inventory: host web1", path: null, line: null },
      replaced: [],
    },
  },
};

describe("variable previews", () => {
  it("names a file with its line", () => {
    expect(fileOf({ layer: "x", path: "site.yml", line: 5 })).toBe("site.yml:5");
    expect(fileOf({ layer: "x", path: "roles/web/vars/main.yml", line: null })).toBe(
      "roles/web/vars/main.yml",
    );
    expect(fileOf({ layer: "extra vars", path: null, line: null })).toBeNull();
  });

  it("finds variables by name, value, layer or file, also a value they replaced", () => {
    expect(previewRows(play, "").map((r) => r.name)).toEqual(["api_token", "deploy_env", "port"]);
    expect(previewRows(play, "PROD").map((r) => r.name)).toEqual(["deploy_env"]);
    expect(previewRows(play, "group_vars/web").map((r) => r.name)).toEqual(["port"]);
    expect(previewRows(play, "inventory").map((r) => r.name)).toEqual(["api_token"]);
  });

  it("polls while it's worked out, and names what it refers to", () => {
    const p = {
      status: "running",
      refs: { c1: { name: "lab-deploy", kind: "ssh" } },
      result: {
        connection: {
          credential: { id: "c1", from: "group targets" },
          gateway: { id: "g9", from: "host" },
        },
      },
    } as unknown as VariablePreview;
    expect(previewBusy(p)).toBe(true);
    expect(previewBusy({ ...p, status: "done" })).toBe(false);
    expect(connectionRef(p, "credential")).toEqual({
      id: "c1",
      name: "lab-deploy",
      kind: "ssh",
      from: "group targets",
      known: true,
    });
    expect(connectionRef(p, "gateway")).toEqual({
      id: "g9",
      name: "g9",
      kind: "gateway",
      from: "host",
      known: false,
    });
  });
});
