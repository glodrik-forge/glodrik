// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { secretsBody, secretsProblem } from "./CredentialSecrets";

const asked = [
  { id: "a", name: "asks", ask_at_launch: ["password", "become_password"] },
  { id: "b", name: "other", ask_at_launch: ["ssh_key_passphrase"] },
];

describe("secrets asked at launch", () => {
  it("needs every one", () => {
    expect(secretsProblem(asked, {})).toBe("Enter each secret asked at launch.");
    expect(secretsProblem(asked, { a: { password: "p", become_password: "b" } })).not.toBeNull();
    const all = { a: { password: "p", become_password: "b" }, b: { ssh_key_passphrase: "k" } };
    expect(secretsProblem(asked, all)).toBeNull();
    expect(secretsProblem([], {})).toBeNull();
  });

  it("sends those asked now, nothing else", () => {
    const entered = {
      a: { password: "p", become_password: "b", extra: "x" },
      gone: { password: "y" },
    };
    expect(secretsBody(asked, entered)).toEqual({
      a: { password: "p", become_password: "b" },
      b: { ssh_key_passphrase: "" },
    });
  });
});
