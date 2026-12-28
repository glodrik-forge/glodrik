// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import {
  type Releases,
  releasesText,
  stepDetails,
  type UpdateStep,
  updateChoices,
  updateLook,
} from "./updates";

const releases = (over: Partial<Releases> = {}): Releases => ({
  installed: "0.3.0",
  newest: null,
  newest_minor: null,
  checked_at: "2026-12-27T10:00:00Z",
  checking: false,
  error: null,
  ...over,
});

describe("updateChoices", () => {
  it("offers the installed version again when nothing is newer", () => {
    expect(updateChoices(releases()).map((c) => c.label)).toEqual([
      "The installed version again (0.3.0)",
      "Another version",
    ]);
  });
  it("offers the newest once when it is of the installed minor version", () => {
    const choices = updateChoices(releases({ newest: "0.3.2", newest_minor: "0.3.2" }));
    expect(choices.map((c) => c.value)).toEqual(["minor", "version"]);
    expect(choices[0].label).toBe("Glodrik 0.3.2");
  });
  it("offers both when the newest is of a later minor version", () => {
    const choices = updateChoices(releases({ newest: "0.4.0", newest_minor: "0.3.2" }));
    expect(choices.map((c) => c.label)).toEqual([
      "Glodrik 0.3.2",
      "Glodrik 0.4.0",
      "Another version",
    ]);
  });
});

describe("releasesText", () => {
  it("names the newer versions", () => {
    expect(releasesText(releases({ newest: "0.4.0", newest_minor: "0.3.2" }))).toBe(
      "Glodrik 0.3.2 and 0.4.0 available",
    );
    expect(releasesText(releases({ newest: "0.3.2", newest_minor: "0.3.2" }))).toBe(
      "Glodrik 0.3.2 available",
    );
  });
  it("tells up to date from never checked", () => {
    expect(releasesText(releases())).toBe("Glodrik is up to date");
    expect(releasesText(releases({ checked_at: null }))).toBe("Not checked for newer versions yet");
    expect(releasesText(releases({ installed: "latest" }))).toBe(
      "Installed from the image tag latest",
    );
  });
});

it("updateLook shows a step as a job status", () => {
  expect(updateLook("verifying")).toEqual({ status: "running", label: "checking" });
  expect(updateLook("skipped")).toEqual({ status: "canceled", label: "skipped" });
  expect(updateLook("failed")).toEqual({ status: "failed" });
});

it("stepDetails says what a step waits for", () => {
  const step = { status: "running", job_status: "pending", assigned_worker: "w2" } as UpdateStep;
  expect(stepDetails(step)).toBe("Queued on the worker w2");
  expect(stepDetails({ ...step, pending_reason: "gateway busy" })).toBe("Queued: gateway busy");
  expect(stepDetails({ ...step, job_status: "running" })).toBe("");
  expect(stepDetails({ ...step, status: "failed", error: "job #3 failed" })).toBe("job #3 failed");
});
