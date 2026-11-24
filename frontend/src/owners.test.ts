import { describe, expect, it } from "vitest";
import { makeOwners } from "./owners";

const org = (id: string, name: string) => ({ id, name, description: "", access: [], galaxy_credential_ids: [], default_credential_id: null });
const team = (id: string, organization_id: string, name: string) => ({ id, organization_id, name, description: "", access: [], default_credential_id: null });

describe("makeOwners", () => {
  it("names teams alone while there's one organization", () => {
    const o = makeOwners([org("o", "Default")], [team("b", "o", "Windows"), team("a", "o", "linux")]);
    expect(o.teams.map((t) => t.name)).toEqual(["linux", "Windows"]);
    expect(o.teamLabel("b")).toBe("Windows");
    expect(o.ownerLabel({ organization_id: "o", team_id: null })).toBe("Default (organization)");
  });
  it("adds the organization once there are several, and sorts by it", () => {
    const o = makeOwners([org("o2", "Beta"), org("o1", "Acme")],
      [team("x", "o2", "Linux"), team("y", "o1", "Network")]);
    expect(o.teams.map((t) => o.teamLabel(t.id))).toEqual(["Acme / Network", "Beta / Linux"]);
    expect(o.ownerLabel({ organization_id: "o2", team_id: "x" })).toBe("Beta / Linux");
  });
});
