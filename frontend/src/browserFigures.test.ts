// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { noteCall, noteNoAnswer, takeReport } from "./browserFigures";

describe("browser figures", () => {
  it("reports calls and failures once, and nothing when nothing happened", () => {
    expect(takeReport()).toBeNull();
    noteCall(0.2, 200);
    noteCall(0.4, 404); // answered: the page's own error, not the server's
    noteCall(1.5, 503);
    noteNoAnswer();
    expect(takeReport()).toEqual({ page_loads: [], calls: [0.2, 0.4], failed: 2 });
    expect(takeReport()).toBeNull();
  });
});
