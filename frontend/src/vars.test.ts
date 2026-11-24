import { describe, expect, it } from "vitest";
import { parseVars, readVars, varsText } from "./components/VarsField";

describe("variables in forms", () => {
  it("take a YAML mapping, empty for none", () => {
    expect(parseVars("")).toEqual({});
    expect(parseVars("# nothing yet\n")).toEqual({});
    expect(parseVars("a: 1\nb: [x, y]\nc:\n  d: true")).toEqual({ a: 1, b: ["x", "y"], c: { d: true } });
    expect(parseVars('{"a": 1}')).toEqual({ a: 1 });  // JSON is YAML too
    expect(parseVars("- 1")).toBeNull();
    expect(parseVars("just text")).toBeNull();
    expect(readVars("a: 1\na: 2").error).toBeTruthy();  // duplicate keys
    expect(readVars("a: [1").error).toBeTruthy();
  });
  it("show as YAML that reads back the same", () => {
    expect(varsText({})).toBe("");
    const vars = { ntp: "pool.ntp.org", ports: [80, 443], nested: { on: true, version: "1.10" } };
    expect(varsText(vars)).toContain("ntp: pool.ntp.org");
    expect(parseVars(varsText(vars))).toEqual(vars);
  });
});
