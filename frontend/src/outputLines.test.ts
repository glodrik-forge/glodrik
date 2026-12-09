// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import type { JobEvent } from "./api";
import { outputRows, paint, showBreaks } from "./outputLines";

const FAILED = String.raw`fatal: [web1]: FAILED! => {"changed": false, "msg": "first\nsecond \"quoted\"\r\nthird C:\\new"}`;

function event(
  counter: number,
  stdout: string,
  status: JobEvent["status"] = null,
  kind = "x",
): JobEvent {
  return { counter, event: kind, host: null, task: null, stdout, status, created_at: "" };
}
const E = "\u001b";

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
  const events = [event(1, "TASK [x] ***\n"), event(2, FAILED, "failed")];
  it("marks the lines a click expands", () => {
    expect(outputRows(events, new Set())).toEqual([
      { text: "TASK [x] ***" },
      { text: "" },
      { text: FAILED, key: "2:0", look: "failed" },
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

describe("colours", () => {
  it("colours a result, a warning and an error, not the headers", () => {
    const rows = outputRows(
      [
        event(1, "\nTASK [x] ***"),
        event(2, "changed: [web1]", "changed"),
        event(3, "[WARNING]: Host 'web1' is using the discovered Python", null, "verbose"),
        event(4, "ERROR! the playbook could not be found", null, "verbose"),
      ],
      new Set(),
    );
    expect(rows.map(paint)).toEqual([
      "",
      "TASK [x] ***",
      `${E}[33mchanged: [web1]${E}[0m`,
      `${E}[93m[WARNING]: Host 'web1' is using the discovered Python${E}[0m`,
      `${E}[31mERROR! the playbook could not be found${E}[0m`,
    ]);
  });
  it("colours the recap's counts above 0 and the host in its worst result's colour", () => {
    const recap = event(
      9,
      "\nPLAY RECAP ***\nweb1 : ok=2    changed=1    unreachable=0    failed=0    skipped=1    rescued=1    ignored=0\nweb2 : ok=1    changed=0    unreachable=0    failed=1    skipped=0    rescued=0    ignored=0",
      null,
      "playbook_on_stats",
    );
    const [, header, web1, web2] = outputRows([recap], new Set()).map(paint);
    expect(header).toBe("PLAY RECAP ***");
    expect(web1).toBe(
      `${E}[33mweb1${E}[0m : ${E}[32mok=2${E}[0m    ${E}[33mchanged=1${E}[0m    unreachable=0    failed=0    ${E}[34mskipped=1${E}[0m    rescued=1    ignored=0`,
    );
    expect(web2.startsWith(`${E}[31mweb2${E}[0m`)).toBe(true);
    expect(web2).toContain(`${E}[31mfailed=1${E}[0m`);
  });
});
