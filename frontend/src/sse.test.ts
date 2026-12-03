// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { expect, it } from "vitest";
import { SseParser } from "./sse";
import { errorMessage } from "./api";

it("parses messages split across chunks", () => {
  const p = new SseParser();
  expect(p.feed("id: 1\nevent: job_event\nda")).toEqual([]);
  expect(p.feed('ta: {"a":1}\n\n: keepalive\n\nevent: end\r\ndata: x\r\ndata: y\r\n\r\n')).toEqual([
    { id: "1", event: "job_event", data: '{"a":1}' },
    { id: undefined, event: "end", data: "x\ny" },
  ]);
});

it("formats FastAPI errors", () => {
  expect(errorMessage({ detail: "name already exists" }, 409)).toBe("name already exists");
  expect(errorMessage({ detail: [{ loc: ["body", "name"], msg: "too long" }] }, 422)).toBe(
    "name: too long",
  );
  expect(errorMessage(null, 500)).toBe("request failed (500)");
});
