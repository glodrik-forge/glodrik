// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { checkHostPattern, isHostPattern } from "./hostPatterns";

describe("host patterns", () => {
  it("tells patterns from names", () => {
    expect(isHostPattern("web1")).toBe(false);
    for (const p of ["web*", "~^db", "a:&b", "!old", "web[0:2]"])
      expect(isHostPattern(p)).toBe(true);
  });
  it("checks typed entries as the API does", () => {
    for (const ok of ["web*", "~^db\\d+$", "backend:&dc1", "!old", "lb"])
      expect(checkHostPattern(ok)).toBeNull();
    for (const bad of ["a,b", "a b", "-x", "~("]) expect(checkHostPattern(bad)).not.toBeNull();
  });
});
