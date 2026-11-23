import { describe, expect, it } from "vitest";
import { MIN_PASSWORD, passwordProblem } from "./pages/Users";

describe("passwordProblem", () => {
  it("accepts long passwords and says nothing while empty", () => {
    expect(passwordProblem("", "rene")).toBeNull();
    expect(passwordProblem("x".repeat(MIN_PASSWORD), "rene")).toBeNull();
  });
  it("rejects short passwords and the username, like the API", () => {
    expect(passwordProblem("x".repeat(MIN_PASSWORD - 1), "rene")).toMatch(/12 characters/);
    expect(passwordProblem("Leonardo.Long", " leonardo.long ")).toMatch(/username/);
  });
});
