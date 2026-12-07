// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { axis, formatValue, GRAPHS, type MetricSeries, namesOf, shape } from "./performance";

const T = (n: number) => new Date(Date.UTC(2026, 11, 2, 9, 0, n * 15)).toISOString();
const s = (
  name: string,
  labels: Record<string, string>,
  points: [string, number][],
  unit = "",
): MetricSeries => ({
  name,
  labels,
  unit,
  resolution: "15s",
  points: points.map(([t, v]) => [t.startsWith("t") ? T(Number(t.slice(1))) : t, v, v, v]),
});

describe("performance graphs", () => {
  it("asks for every figure once", () => {
    expect(namesOf("api")).toContain("http.server.duration.rate");
    expect(new Set(namesOf("worker")).size).toBe(namesOf("worker").length);
  });

  it("matches labels, splits by one and aligns times", () => {
    const requests = GRAPHS.api[0];
    const got = shape(requests, [
      s("http.server.duration.rate", { outcome: "ok" }, [
        ["t1", 2],
        ["t2", 3],
      ]),
      s("http.server.duration.rate", { outcome: "error" }, [["t2", 1]]),
    ]);
    expect(got.times).toEqual([Date.parse(T(1)), Date.parse(T(2))]);
    expect(got.lines).toEqual([
      { label: "Answered", tone: undefined, data: [2, 3] },
      { label: "Server errors", tone: "danger", data: [0, 1] }, // a rate: nothing counted is 0
    ]);
    const cpu = shape(GRAPHS.worker[1], [
      s("system.cpu.utilization", { state: "user" }, [["t1", 0.2]]),
      s("system.cpu.utilization", { state: "idle" }, [["t1", 0.7]]),
      s("system.cpu.utilization", { state: "system" }, [["t1", 0.1]]),
    ]);
    expect(cpu.lines.map((l) => l.label)).toEqual(["system", "user"]); // idle left out
  });

  it("adds up gateways and workers, takes the highest percentile", () => {
    const got = shape(GRAPHS.brokers[2], [
      s("glodrik.broker.connect.duration.p95", { gateway: "a" }, [["t1", 0.4]]),
      s("glodrik.broker.connect.duration.p95", { gateway: "b" }, [["t1", 1.5]]),
    ]);
    expect(got.lines[1].data).toEqual([1.5]);
    const conns = shape(GRAPHS.gateway[2], [
      s("glodrik.broker.connections", { gateway: "a", result: "ok" }, [["t1", 2]]),
      s("glodrik.broker.connections", { gateway: "a", result: "ok" }, [["t1", 3]]),
    ]);
    expect(conns.lines).toEqual([{ label: "Opened", tone: undefined, data: [5] }]);
    // Each worker's latest check: 1 reached, 0 not; added up, the workers that reach it.
    const up = shape(GRAPHS.gateway[0], [
      s("glodrik.gateway.up", { gateway: "a" }, [["t1", 1]]),
      s("glodrik.gateway.up", { gateway: "a" }, [["t1", 0]]),
      s("glodrik.gateway.up", { gateway: "a" }, [["t1", 1]]),
    ]);
    expect(up.lines[0].data).toEqual([2]);
  });

  it("lays lines on the period's axis: rates 0 where nothing was counted, others empty", () => {
    const now = Date.parse(T(4)) + 3_000;
    const grid = axis("1h", now);
    expect(grid.length).toBe(240);
    expect(grid[grid.length - 1]).toBe(Date.parse(T(4)));
    const rate = shape(
      GRAPHS.gateway[2],
      [s("glodrik.broker.connections", { result: "ok" }, [["t3", 0.4]])],
      grid,
    );
    expect(rate.lines[0].data.slice(-3)).toEqual([0, 0.4, 0]);
    const gauge = shape(GRAPHS.postgresql[0], [s("postgresql.connections", {}, [["t3", 5]])], grid);
    expect(gauge.lines[0].data.slice(-2)).toEqual([5, null]);
    expect(shape(GRAPHS.postgresql[0], [], grid).times).toEqual([]); // nothing measured: "No figures"
  });

  it("reads milliseconds as seconds", () => {
    const got = shape(GRAPHS.api[1], [
      s("http.server.duration.p50", { outcome: "ok" }, [["t1", 250]], "ms"),
    ]);
    expect(got.lines[0].data).toEqual([0.25]);
  });

  it("formats values", () => {
    expect(formatValue("percent", 0.256)).toBe("26 %");
    expect(formatValue("percent", 0.05)).toBe("5.0 %");
    // Small shares keep two significant digits: a process idling at 0.05 % of the host doesn't read 0.0 %.
    expect(formatValue("percent", 0.0005)).toBe("0.05 %");
    expect(formatValue("percent", 0.00375)).toBe("0.38 %");
    expect(formatValue("percent", 0.0001)).toBe("0.01 %");
    expect(formatValue("percent", 0)).toBe("0 %");
    expect(formatValue("percent", 1e-8)).toBe("< 0.001 %");
    expect(formatValue("bytes", 3 * 1024 * 1024)).toBe("3.0 MB");
    expect(formatValue("rate", 0.5)).toBe("0.50/s");
    expect(formatValue("seconds", 0.25)).toBe("250 ms");
    expect(formatValue("count", 4)).toBe("4");
  });
});
