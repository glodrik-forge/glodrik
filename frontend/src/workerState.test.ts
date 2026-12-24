// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import { describe, expect, it } from "vitest";
import { type WorkerState, workerHealth, workerWhy, workerWord } from "./workerState";

const w = (o: Partial<WorkerState> = {}): WorkerState => ({
  online: true,
  state: "online",
  version: "0.2.2",
  other_version: false,
  down_reason: null,
  copies: [],
  ...o,
});

describe("worker state", () => {
  it("is ok online, down offline or down, off when disabled", () => {
    expect([workerHealth(w()), workerWord(w()), workerWhy(w())]).toEqual(["ok", "online", null]);
    expect([workerHealth(w({ online: false })), workerWord(w({ online: false }))]).toEqual([
      "down",
      "offline",
    ]);
    const down = w({ state: "down", down_reason: "copy failed" });
    expect([workerHealth(down), workerWhy(down)]).toEqual(["down", "copy failed"]);
    expect(workerHealth(w({ state: "disabled" }))).toBe("off");
  });

  it("warns of a version too old for Glodrik", () => {
    const old = w({ version: "0.2.1", other_version: true });
    expect([workerHealth(old), workerWord(old)]).toEqual(["warning", "too old"]);
    expect(workerWhy(old)).toBe(
      "It runs 0.2.1, too old for this Glodrik: it gets no jobs until it's updated.",
    );
    // Offline or disabled says that first.
    expect(workerWord({ ...old, online: false })).toBe("offline");
    expect(workerHealth({ ...old, state: "disabled" })).toBe("off");
  });

  it("warns while copies are running or failed", () => {
    expect(workerHealth(w({ copies: [{ status: "failed" }] }))).toBe("warning");
  });
});
