import { describe, expect, it } from "vitest";
import { parseVars, varsText } from "./components/VarsField";

describe("variables in forms", () => {
  it("take a JSON object, empty for none", () => {
    expect(parseVars("")).toEqual({});
    expect(parseVars('{"a": 1}')).toEqual({ a: 1 });
    expect(parseVars("[1]")).toBeNull();
    expect(parseVars("1")).toBeNull();
    expect(parseVars("{a: 1}")).toBeNull();
    expect(varsText({})).toBe("");
    expect(parseVars(varsText({ a: [1, 2] }))).toEqual({ a: [1, 2] });
  });
});
