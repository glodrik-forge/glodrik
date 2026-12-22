// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { runsFor } from "./launchedBy";

const scheduled = {
  kind: "playbook",
  trigger: "schedule",
  launched_by: "schedule (Nightly)",
  webhook_info: null,
} as const;

describe("runsFor", () => {
  it("names the template's team for schedules and webhooks", () => {
    expect(runsFor(scheduled)).toBe(", for the template's team");
    expect(runsFor({ ...scheduled, kind: "project_sync" })).toBe("");
    expect(runsFor({ ...scheduled, launched_by: "alice" })).toBe(", with alice's rights");
    expect(runsFor({ ...scheduled, trigger: "manual", launched_by: "alice" })).toBe("");
  });
});
