// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { Credential, CredentialUse } from "./api";
import {
  credentialSummary,
  inheritedVaults,
  KIND_OPTIONS,
  placeLink,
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
