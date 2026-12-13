// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { checkVars, parseVars, plainVars, varsText } from "./components/VarsField";

const reserved = {
  names: new Set(["ansible_user", "ansible_connection", "ansible_group_priority"]),
  allowed: { ansible_connection: ["local"] },
};

describe("variables in forms", () => {
  it("take a YAML mapping, empty for none", () => {
    expect(parseVars("")).toEqual({});
    expect(parseVars("# nothing yet\n")).toEqual({});
    expect(parseVars("a: 1\nb: [x, y]\nc:\n  d: true")).toEqual({
      a: 1,
      b: ["x", "y"],
      c: { d: true },
    });
    expect(parseVars('{"a": 1}')).toEqual({ a: 1 }); // JSON is YAML too
    expect(parseVars("- 1")).toBeNull();
    expect(parseVars("just text")).toBeNull();
  });

  it("say where it's wrong, in plain words", () => {
    const tab = checkVars("a: 1\n\tb: 2");
    expect(tab.error).toMatchObject({
      line: 2,
      col: 1,
      message: "Indent with spaces, not tabs.",
      text: "\tb: 2",
    });
    expect(checkVars("a:1\nb: 2").error?.message).toContain("space after the colon");
    expect(checkVars("a:\n  b: 1\n c: 2").error).toMatchObject({ line: 3 });
    expect(checkVars("a: 1\na: 2").error).toMatchObject({
      line: 2,
      message: expect.stringContaining("set each variable once"),
    });
    expect(checkVars('a: "abc').error?.message).toContain("isn't closed");
    expect(checkVars("url: http://x:80/a b: c").error?.message).toContain("needs quotes");
    expect(checkVars("- a\n- b").error?.message).toContain("mapping");
  });

  it("refuse variables Glodrik sets itself", () => {
    const c = checkVars("role: web\nansible_user: root", reserved);
    expect(c.vars).toBeNull();
    expect(c.error).toMatchObject({
      line: 2,
      message: expect.stringContaining("ansible_user is set by Glodrik"),
    });
    expect(checkVars("nested:\n  ansible_user: x", reserved).vars).not.toBeNull(); // only top-level names
    expect(checkVars("ansible_group_priority: 10", reserved).error).toMatchObject({
      message: expect.stringContaining("Priority field"),
    });
  });

  it("allow a reserved variable's allowed value only", () => {
    expect(checkVars("ansible_connection: local", reserved).vars).toEqual({
      ansible_connection: "local",
    });
    expect(checkVars("ansible_connection: ssh", reserved).error).toMatchObject({
      message: expect.stringContaining("ansible_connection can only be local here"),
    });
  });

  it("name every value a reserved variable may have", () => {
    const inventory = { ...reserved, allowed: { ansible_connection: ["ssh", "local", "psrp"] } };
    expect(checkVars("ansible_connection: psrp", inventory).error).toBeNull();
    expect(checkVars("ansible_connection: docker", inventory).error).toMatchObject({
      message: expect.stringContaining("can only be ssh, local or psrp here"),
    });
  });

  it("warn about values that don't mean what Ansible users expect", () => {
    const c = checkVars(
      "enabled: yes\nversion: 1.10\nmode: 0755\nok: 'yes'\nflag: true\nport: 8080\npi: 3.14",
    );
    expect(c.vars).not.toBeNull();
    expect(c.warnings.map((w) => w.line)).toEqual([1, 2, 3]);
    expect(c.warnings[0]!.message).toContain("not a boolean");
    expect(c.warnings[1]!.message).toContain('quote it ("1.10")');
    expect(c.warnings[2]!.message).toContain("octal");
  });

  it("show as YAML that reads back the same", () => {
    expect(varsText({})).toBe("");
    const vars = {
      ntp: "pool.ntp.org",
      ports: [80, 443],
      nested: { on: true, version: "1.10", mode: "0755", ok: "yes" },
    };
    expect(varsText(vars)).toContain("ntp: pool.ntp.org");
    expect(parseVars(varsText(vars))).toEqual(vars);
    expect(checkVars(varsText(vars)).warnings).toEqual([]); // what Glodrik writes needs no warning
  });
});

describe("texts that are no templates", () => {
  const vars = { a: { __ansible_unsafe: "{{ x }}" }, l: [{ __ansible_unsafe: "y" }] };

  it("show as plain texts and, in the editor, as !unsafe that reads back the same", () => {
    expect(varsText(plainVars(vars))).toBe('a: "{{ x }}"\nl:\n  - "y"\n');
    expect(varsText(vars)).toContain("!unsafe");
    expect(parseVars(varsText(vars))).toEqual(vars);
  });
});

describe("encrypted values", () => {
  const vaulted = {
    pw: { __ansible_vault: "$ANSIBLE_VAULT;1.2;AES256;prod\n6162\n6364\n" },
    nested: { x: 1 },
  };

  it("show as Ansible's !vault blocks and read back the same", () => {
    const text = varsText(vaulted);
    expect(text).toBe(
      "pw: !vault |\n  $ANSIBLE_VAULT;1.2;AES256;prod\n  6162\n  6364\nnested:\n  x: 1\n",
    );
    expect(checkVars(text, { names: new Set(), allowed: {} })).toEqual({
      vars: vaulted,
      error: null,
      warnings: [],
    });
  });
});
