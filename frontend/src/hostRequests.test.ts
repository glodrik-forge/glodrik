// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { ruleValueProblem } from "./hostRequests";

describe("ruleValueProblem", () => {
  it("takes text with variables", () => {
    expect(ruleValueProblem("{{ inventory_hostname }}")).toBeNull();
    expect(ruleValueProblem("{{glodrik_fqdn}}.example.com")).toBeNull();
    expect(ruleValueProblem("laptop-{{ id }}.{{ domain }}")).toBeNull();
  });

  it("refuses filters, expressions and empty values", () => {
    expect(ruleValueProblem("{{ inventory_hostname | upper }}")).toMatch(/without filters/);
    expect(ruleValueProblem("{% if x %}a{% endif %}")).toMatch(/without filters/);
    expect(ruleValueProblem("{{ a }")).toMatch(/without filters/);
    expect(ruleValueProblem("  ")).toMatch(/Enter/);
    expect(ruleValueProblem("x".repeat(254))).toMatch(/253/);
  });
});
