// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { otherVersion } from "./apiVersion";

describe("the API's version against this page's", () => {
  it("names the API's when they differ", () => {
    expect(otherVersion("0.2.4", "0.2.5")).toBe("0.2.5");
    expect(otherVersion("0.2.5", "0.2.4")).toBe("0.2.4");
  });

  it("says nothing when they're the same or one is unknown", () => {
    expect(otherVersion("0.2.4", "0.2.4")).toBeNull();
    expect(otherVersion("", "0.2.4")).toBeNull();
    expect(otherVersion("0.2.4", "")).toBeNull();
  });
});
