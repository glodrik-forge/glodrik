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

describe("afterSignIn", () => {
  it("goes back to the page asked for, never to the login's own addresses", async () => {
    const { afterSignIn } = await import("./pages/Login");
    expect(afterSignIn("/templates/1", "?tab=jobs")).toBe("/templates/1?tab=jobs");
    expect(afterSignIn("/login", "?sso_error=x")).toBe("/");
    expect(afterSignIn("/login/sso", "?code=x")).toBe("/");
  });
});

describe("directoryGroups", () => {
  it("takes one per line or comma-separated, without blanks or repeats", async () => {
    const { directoryGroups } = await import("./pages/Organization");
    expect(directoryGroups(" linux-ops\n\n/it/dba, linux-ops\n")).toEqual(["linux-ops", "/it/dba"]);
    expect(directoryGroups("")).toEqual([]);
  });
});

describe("setupSnippet", () => {
  it("installs the collection from this Glodrik and sets the plugin's environment", async () => {
    const { setupSnippet } = await import("./components/ReportTokens");
    const s = setupSnippet("https://glodrik.example.com", "glodrik_rt_x");
    expect(s.split("\n")).toEqual([
      "ansible-galaxy collection install https://glodrik.example.com/api/external/collection",
      "export GLODRIK_REPORT_URL=https://glodrik.example.com",
      "export GLODRIK_REPORT_TOKEN=glodrik_rt_x",
      "export ANSIBLE_CALLBACKS_ENABLED=glodrik.report.report",
    ]);
  });
});

describe("cliSnippet", () => {
  it("downloads the CLI from this Glodrik and signs in to it", async () => {
    const { cliSnippet } = await import("./components/ApiTokens");
    const s = cliSnippet("https://glodrik.example.com");
    expect(s).toContain("https://glodrik.example.com/api/cli/glodrik.pyz");
    expect(s).toContain("glodrik login --url https://glodrik.example.com");
  });
});
