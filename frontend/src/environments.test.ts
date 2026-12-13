// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { ExecutionEnvironment } from "./api";
import {
  coreMinor,
  coreVersions,
  environmentDefault,
  IMAGE,
  registryHost,
  registryOf,
  stateOf,
  stateWord,
} from "./environments";

const ee = (over: Partial<ExecutionEnvironment> = {}): ExecutionEnvironment =>
  ({
    id: "1",
    name: "ee",
    description: "",
    image: "quay.io/a/b:1",
    pull: "missing",
    registry_credential_id: null,
    inspection: null,
    inspection_status: null,
    inspection_error: null,
    inspection_worker: null,
    inspected_at: null,
    missing: [],
    created_at: "",
    updated_at: "",
    organization_id: "o",
    team_id: null,
    ...over,
  }) as ExecutionEnvironment;
const inspected = (core: string | null) => ({
  digest: null,
  python: null,
  ansible_core: core,
  ansible_runner: null,
  collections: [],
  tools: {},
  os: null,
});

describe("environments", () => {
  it("reads the registry as podman does", () => {
    expect(registryOf("quay.io/ansible/awx-ee:latest")).toBe("quay.io");
    expect(registryOf("localhost/ee:dev")).toBe("localhost");
    expect(registryOf("registry:5000/ee")).toBe("registry:5000");
    expect(registryOf("ansible/ee")).toBe("docker.io");
    expect(registryOf("ee")).toBe("docker.io");
    expect(registryHost("https://quay.io/")).toBe("quay.io");
  });

  it("checks images", () => {
    expect(IMAGE.test("quay.io/ansible/awx-ee:24.6.1")).toBe(true);
    expect(IMAGE.test("Not An Image")).toBe(false);
  });

  it("tells the state from the latest inspection", () => {
    expect(stateOf(ee())).toBe("never");
    expect(stateOf(ee({ inspection_status: "pending" }))).toBe("waiting");
    expect(stateOf(ee({ inspection_status: "running", inspection: inspected("2.18.1") }))).toBe(
      "inspecting",
    );
    expect(stateOf(ee({ inspection_status: "failed" }))).toBe("failed");
    expect(stateOf(ee({ inspection_status: "ok", inspection: inspected("2.18.1") }))).toBe("ready");
    const lacking = ee({
      inspection_status: "ok",
      inspection: inspected("2.18.1"),
      missing: ["ssh"],
    });
    expect(stateOf(lacking)).toBe("lacking");
    expect(stateWord(lacking)).toBe("Lacks ssh");
  });

  it("orders ansible-core versions newest first", () => {
    const ees = [
      ee({ inspection: inspected("2.9.27") }),
      ee(),
      ee({ inspection: inspected("2.18.17") }),
      ee({ inspection: inspected("2.18.1") }),
      ee({ inspection: inspected("2.16.19") }),
    ];
    expect(coreMinor(ees[2]!)).toBe("2.18");
    expect(coreVersions(ees)).toEqual(["2.18", "2.16", "2.9", "Not inspected"]);
  });
});

describe("environmentDefault", () => {
  const ees = [
    { id: "b", built_in: true, organization_id: "o" },
    { id: "x", built_in: true, organization_id: "other" },
  ] as ExecutionEnvironment[];
  const at = (id: string | null) => ({ id: "o", default_execution_environment_id: id });
  it("is the team's, else the organization's, else the built-in one", () => {
    expect(environmentDefault(at("t"), at("o1"), ees)).toEqual({ id: "t", from: "team" });
    expect(environmentDefault(at(null), at("o1"), ees)).toEqual({ id: "o1", from: "organization" });
    expect(environmentDefault(null, at(null), ees)).toEqual({ id: "b", from: "built_in" });
    expect(environmentDefault(null, at(null), undefined)).toBeNull();
  });
});
