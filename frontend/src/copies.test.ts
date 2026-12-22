// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { COPIES, copyName } from "./copies";

describe("copies", () => {
  it("suggests the name with (copy)", () => {
    expect(copyName("Patch servers")).toBe("Patch servers (copy)");
  });
  it("opens each copy on its page, a gateway's on its form", () => {
    expect(COPIES.execution_environment.page("x")).toBe("/environments/x");
    expect(COPIES.notifier.page("x")).toBe("/notifications/x");
    expect(COPIES.gateway.page("x")).toBe("/topology/gateways/x/edit");
  });
});
