// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { Capability } from "./api";
import { defaultOwner } from "./components/OwnerSelect";
import { makeOwners } from "./owners";

const org = (id: string, name: string) => ({
  id,
  name,
  description: "",
  access: [],
  galaxy_credential_ids: [],
  default_credential_id: null,
  default_vault_credential_ids: [],
  default_execution_environment_id: null,
});
const team = (id: string, organization_id: string, name: string) => ({
  id,
  organization_id,
  name,
  description: "",
  access: [],
  default_credential_id: null,
  default_vault_credential_ids: [],
  default_execution_environment_id: null,
});

describe("makeOwners", () => {
  it("names teams alone while there's one organization", () => {
    const o = makeOwners(
      [org("o", "Default")],
      [team("b", "o", "Windows"), team("a", "o", "linux")],
    );
    expect(o.teams.map((t) => t.name)).toEqual(["linux", "Windows"]);
    expect(o.teamLabel("b")).toBe("Windows");
    expect(o.ownerLabel({ organization_id: "o", team_id: null })).toBe("Default (organization)");
    expect(o.ownedLabel("Production", { organization_id: "o", team_id: "b" })).toBe(
      "Production · Windows",
    );
    expect(o.ownedLabel("Shared", { organization_id: "o", team_id: null })).toBe(
      "Shared · Default",
    );
    expect(o.ownerTag({ organization_id: "o", team_id: "b" })).toBe("Windows");
    expect(o.inheritedTag("team", "b", "o")).toBe("from Windows");
    expect(o.inheritedTag("organization", "b", "o")).toBe("from Default");
    expect(o.inheritedTag("built_in", null, "o")).toBe("Built in");
  });
  it("adds the organization once there are several, and sorts by it", () => {
    const o = makeOwners(
      [org("o2", "Beta"), org("o1", "Acme")],
      [team("x", "o2", "Linux"), team("y", "o1", "Network")],
    );
    expect(o.teams.map((t) => o.teamLabel(t.id))).toEqual(["Acme / Network", "Beta / Linux"]);
    expect(o.ownerLabel({ organization_id: "o2", team_id: "x" })).toBe("Beta / Linux");
  });
});

describe("defaultOwner", () => {
  const edit: Capability[] = ["view", "use", "edit"];
  const o = { ...org("o", "Default"), access: edit };
  const lab = { ...team("l", "o", "Lab"), access: edit };
  const ro = team("r", "o", "Readers");
  it("takes the team chosen in the sidebar, if the user may create in it", () => {
    expect(defaultOwner(makeOwners([o], [lab, ro], null, "l"))).toBe("team:l");
    expect(defaultOwner(makeOwners([o], [lab, ro], null, "r"))).toBe("");
  });
  it("else the only place the user may create in, and nothing while the teams load", () => {
    expect(defaultOwner(makeOwners([org("o", "Default")], [lab, ro]))).toBe("team:l");
    expect(defaultOwner(makeOwners([o], [lab]))).toBe("");
    expect(defaultOwner(makeOwners([org("o", "Default")], [lab], null, null, false))).toBe("");
  });
});
