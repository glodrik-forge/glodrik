// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { formatValue, GRAPHS, namesOf, shape, type MetricSeries } from "./performance";

const s = (name: string, labels: Record<string, string>, points: [string, number][], unit = ""): MetricSeries =>
  ({ name, labels, unit, resolution: "15s", points: points.map(([t, v]) => [t, v, v, v]) });

describe("performance graphs", () => {
  it("asks for every figure once", () => {
    expect(namesOf("api")).toContain("http.server.duration.rate");
    expect(new Set(namesOf("worker")).size).toBe(namesOf("worker").length);
  });

  it("matches labels, splits by one and aligns times", () => {
    const requests = GRAPHS.api[0];
    const got = shape(requests, [
      s("http.server.duration.rate", { outcome: "ok" }, [["t1", 2], ["t2", 3]]),
      s("http.server.duration.rate", { outcome: "error" }, [["t2", 1]]),
    ]);
    expect(got.times).toEqual(["t1", "t2"]);
    expect(got.lines).toEqual([
      { label: "Answered", tone: undefined, data: [2, 3] },
      { label: "Server errors", tone: "danger", data: [null, 1] },
    ]);
    const cpu = shape(GRAPHS.worker[1], [
      s("system.cpu.utilization", { state: "user" }, [["t1", 0.2]]),
      s("system.cpu.utilization", { state: "idle" }, [["t1", 0.7]]),
      s("system.cpu.utilization", { state: "system" }, [["t1", 0.1]]),
    ]);
    expect(cpu.lines.map((l) => l.label)).toEqual(["system", "user"]);  // idle left out
  });

  it("reads milliseconds as seconds", () => {
    const got = shape(GRAPHS.api[1], [s("http.server.duration.p50", { outcome: "ok" }, [["t1", 250]], "ms")]);
    expect(got.lines[0].data).toEqual([0.25]);
  });

  it("formats values", () => {
    expect(formatValue("percent", 0.256)).toBe("26 %");
    expect(formatValue("bytes", 3 * 1024 * 1024)).toBe("3.0 MB");
    expect(formatValue("rate", 0.5)).toBe("0.50/s");
    expect(formatValue("seconds", 0.25)).toBe("250 ms");
    expect(formatValue("count", 4)).toBe("4");
  });
});
