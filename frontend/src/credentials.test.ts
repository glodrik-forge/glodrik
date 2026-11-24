import { describe, expect, it } from "vitest";
import type { Group, Host } from "./api";
import { defaultCredential, resolveCredential } from "./credentials";

const g = (name: string, o: Partial<Group> = {}): Group => ({
  id: name, name, hosts: [], children: [], vars: {}, priority: null, credential_id: null, gateway_id: null,
  manual: true, sources: [], sourced_hosts: [], sourced_children: [], ...o,
});
const h = (name: string, credential_id: string | null = null): Host => ({
  id: name, name, address: "10.0.0.1", port: 22, vars: {}, credential_id, gateway_id: null, manual: true, sources: [],
});

describe("credentials", () => {
  const groups = [g("linux", { hosts: ["a", "b"], credential_id: "linux" }), g("web", { hosts: ["a"], priority: 10, credential_id: "web" })];
  const fallback = defaultCredential("tpl", "team", "org");

  it("takes the host's, then its last group's in Ansible's order, then the default", () => {
    expect(resolveCredential(h("a", "own"), groups, fallback)).toEqual({ credentialId: "own", from: "host" });
    expect(resolveCredential(h("a"), groups, fallback)).toEqual({ credentialId: "web", from: "group", group: "web" });
    expect(resolveCredential(h("b"), groups, fallback)).toEqual({ credentialId: "linux", from: "group", group: "linux" });
    expect(resolveCredential(h("c"), groups, fallback)).toEqual({ credentialId: "tpl", from: "template" });
  });

  it("falls back from the template to the team's and the organization's defaults", () => {
    expect(defaultCredential(null, "team", "org")).toEqual({ credentialId: "team", from: "team" });
    expect(defaultCredential(null, null, "org")).toEqual({ credentialId: "org", from: "organization" });
    expect(defaultCredential(null, null, null)).toEqual({ credentialId: null, from: "none" });
  });
});
