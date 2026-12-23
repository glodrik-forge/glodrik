// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { Credential, CredentialUse } from "./api";
import {
  connectionFields,
  connectionLabel,
  credentialDefault,
  credentialSummary,
  defaultPort,
  inheritedVaults,
  KIND_OPTIONS,
  machineValid,
  placeLink,
  type SecretField,
  secretFields,
  secretLabel,
  secretRequired,
  vaultDefaults,
} from "./credentials";

const cred = (patch: Partial<Credential>): Credential => ({
  id: "c",
  name: "c",
  kind: "ssh",
  username: "",
  url: null,
  auth_url: null,
  certificates: null,
  environment: null,
  has_ssh_private_key: false,
  has_password: false,
  has_become_password: false,
  has_ssh_key_passphrase: false,
  has_client_certificate: false,
  ask_at_launch: [],
  platform: null,
  connection: null,
  created_at: "",
  updated_at: "",
  organization_id: "o",
  team_id: null,
  access: [],
  ...patch,
});
const use = (patch: Partial<CredentialUse>): CredentialUse => ({
  kind: "host",
  id: "h",
  name: "h",
  role: "",
  inventory_id: "i",
  ...patch,
});

describe("credentials", () => {
  it("sums a credential up for its row", () => {
    expect(credentialSummary(cred({ url: "https://quay.io", username: "bot" }), 0)).toBe(
      "https://quay.io (bot)",
    );
    expect(credentialSummary(cred({ kind: "ca" }), 1)).toBe("1 certificate");
    expect(
      credentialSummary(
        cred({
          kind: "environment",
          environment: [
            { name: "A", file: false },
            { name: "B", file: true },
          ],
        }),
        0,
      ),
    ).toBe("2 entries");
    expect(credentialSummary(cred({ kind: "vault" }), 0)).toBe("Vault ID default");
    expect(credentialSummary(cred({ username: "deploy" }), 0)).toBe("deploy");
  });
  it("names a kind's password", () => {
    expect(secretLabel("netbox", "password")).toBe("Token");
    expect(secretLabel("entra", "password")).toBe("Client secret");
    expect(secretLabel("ssh", "become_password")).toBe("Become password");
    expect(secretRequired("vault", "password")).toBe(true);
    expect(secretRequired("ssh", "password")).toBe(false);
  });
  it("opens where a credential is used", () => {
    expect(placeLink(use({ kind: "host" }))).toBe("/inventories/i/hosts/h");
    expect(placeLink(use({ kind: "inventory_source" }))).toBe("/inventories/i?tab=sources");
    expect(placeLink(use({ kind: "team", id: "t" }))).toBe("/templates?team=t");
    expect(placeLink(use({ kind: "execution_environment", id: "e" }))).toBe("/environments/e");
  });
});

describe("a machine credential", () => {
  const having =
    (...set: SecretField[]) =>
    (f: SecretField) =>
      set.includes(f);

  it("shows what its platform and connection use", () => {
    expect(connectionFields("unix", {})).toEqual(["port"]);
    expect(secretFields("ssh", "unix", {})).toContain("ssh_private_key");
    expect(secretFields("ssh", "windows", {})).toEqual([
      "password",
      "client_certificate",
      "become_password",
    ]);
    expect(secretFields("ssh", "windows", { auth: "certificate" })).not.toContain("password");
    expect(secretFields("ssh", "windows", { auth: "ntlm" })).not.toContain("client_certificate");
    expect(secretFields("ssh", "windows", { type: "ssh" })).toContain("ssh_private_key");
    expect(connectionFields("windows", { type: "ssh" })).toEqual(["type", "port", "shell_type"]);
    expect(connectionFields("windows", {})).toContain("cert_validation");
    expect(connectionFields("windows", { protocol: "http" })).toContain("message_encryption");
    expect(connectionFields("windows", {})).toContain("domain_controllers");
    expect(connectionFields("windows", { auth: "ntlm" })).not.toContain("domain_controllers");
    // Certificate logins are HTTPS only.
    expect(connectionFields("windows", { auth: "certificate", protocol: "http" })).not.toContain(
      "protocol",
    );
    expect(connectionLabel({}, "type")).toBe("Default: WinRM (psrp)");
    expect(connectionLabel({ type: "psrp" }, "type")).toBe("WinRM (psrp)");
  });
  it("has its connection's default port", () => {
    expect(defaultPort("unix", {})).toBe(22);
    expect(defaultPort("windows", { type: "ssh" })).toBe(22);
    expect(defaultPort("windows", {})).toBe(5986);
    expect(defaultPort("windows", { protocol: "http" })).toBe(5985);
  });
  it("needs the login its connection uses, the rest is optional", () => {
    expect(machineValid("unix", {}, "root", having())).toBe(true);
    expect(machineValid("unix", {}, "", having("password"))).toBe(false);
    expect(machineValid("windows", {}, "Administrator", having())).toBe(true);
    expect(machineValid("windows", {}, "", having("client_certificate"))).toBe(true);
    expect(machineValid("windows", { auth: "ntlm" }, "Administrator", having())).toBe(false);
    const kerberos = { auth: "kerberos" } as const;
    expect(machineValid("windows", kerberos, "LAB\\ops", having("password"))).toBe(false);
    expect(machineValid("windows", kerberos, "ops@lab.test", having("password"))).toBe(true);
    expect(machineValid("windows", { type: "ssh" }, "a", having("ssh_private_key"))).toBe(true);
    expect(machineValid("windows", { type: "ssh" }, "a", having())).toBe(false);
  });
});

describe("KIND_OPTIONS", () => {
  it("lists the kinds by name", () => {
    const labels = KIND_OPTIONS.map((o) => o.label);
    expect(labels).toEqual([...labels].sort((a, b) => a.localeCompare(b)));
    expect(labels[0]).toBe("Amazon Web Services");
  });
});

describe("inheritedVaults", () => {
  const vault = (id: string, vaultId: string) =>
    cred({ id, name: id, kind: "vault", username: vaultId });
  const byId = new Map(
    [
      vault("own-prod", "prod"),
      vault("team-prod", "prod"),
      vault("team-test", "test"),
      vault("org-test", "test"),
      vault("org-shared", "shared"),
      vault("org-default", ""),
    ].map((c) => [c.id, c]),
  );
  const defaults = vaultDefaults(
    { default_vault_credential_ids: ["team-prod", "team-test"] },
    { default_vault_credential_ids: ["org-test", "org-shared", "org-default"] },
  );

  it("adds the team's, then the organization's defaults for vault IDs nothing before has", () => {
    expect(inheritedVaults(["own-prod"], defaults, byId)).toEqual([
      { id: "team-test", from: "team" },
      { id: "org-shared", from: "organization" },
      { id: "org-default", from: "organization" },
    ]);
    expect(
      inheritedVaults(
        [],
        vaultDefaults(null, { default_vault_credential_ids: ["org-test"] }),
        byId,
      ),
    ).toEqual([{ id: "org-test", from: "organization" }]);
  });

  it("counts one the user can't see as its own vault ID", () => {
    expect(
      inheritedVaults(
        ["hidden"],
        vaultDefaults({ default_vault_credential_ids: ["hidden2"] }, null),
        byId,
      ),
    ).toEqual([{ id: "hidden2", from: "team" }]);
  });
});

describe("credentialDefault", () => {
  it("takes the team's default, else the organization's", () => {
    const org = { id: "o", default_credential_id: "oc" };
    expect(credentialDefault({ id: "t", default_credential_id: "tc" }, org)).toEqual({
      id: "tc",
      from: "team",
    });
    expect(credentialDefault({ id: "t", default_credential_id: null }, org)).toEqual({
      id: "oc",
      from: "organization",
    });
    expect(credentialDefault(null, { ...org, default_credential_id: null })).toBeNull();
  });
});
