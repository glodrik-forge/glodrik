// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { JobEvent } from "./api";
import { outputRows, showBreaks } from "./outputLines";

const FAILED = String.raw`fatal: [web1]: FAILED! => {"changed": false, "msg": "first\nsecond \"quoted\"\r\nthird C:\\new"}`;

function event(counter: number, stdout: string): JobEvent {
  return { counter, event: "x", host: null, task: null, stdout, status: null, created_at: "" };
}

describe("showBreaks", () => {
  it("undoes the escapes of a message with line breaks", () => {
    expect(showBreaks(FAILED)).toBe(
      'fatal: [web1]: FAILED! => {"changed": false, "msg": "first\nsecond "quoted"\nthird C:\\new"}',
    );
  });
  it("leaves lines without a line break alone", () => {
    expect(showBreaks("ok: [web1]")).toBeNull();
    expect(showBreaks(String.raw`"path": "C:\\new"`)).toBeNull();
  });
});

describe("outputRows", () => {
  const events = [event(1, "TASK [x] ***\n"), event(2, FAILED)];
  it("marks the lines a click expands", () => {
    expect(outputRows(events, new Set())).toEqual([
      { text: "TASK [x] ***" },
      { text: "" },
      { text: FAILED, key: "2:0" },
    ]);
  });
  it("shows an expanded line's breaks, each part with the same key", () => {
    const rows = outputRows(events, new Set(["2:0"]));
    expect(rows.slice(2).map((r) => r.text)).toEqual([
      'fatal: [web1]: FAILED! => {"changed": false, "msg": "first',
      'second "quoted"',
      'third C:\\new"}',
    ]);
    expect(rows.slice(2).every((r) => r.key === "2:0")).toBe(true);
  });
});
