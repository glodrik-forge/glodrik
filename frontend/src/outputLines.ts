// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import type { JobEvent, ResultStatus } from "./api";

const ESCAPES: Record<string, string> = { n: "\n", t: "\t", '"': '"', "\\": "\\" };

/**
 * A task result's line with its JSON escapes undone, so "\n" in a message
 * becomes a line break; null if the line has no "\n" to show.
 */
export function showBreaks(line: string): string | null {
  let out = "";
  let breaks = false;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    const next = line[i + 1];
    if (c === "\\" && next !== undefined && next in ESCAPES) {
      out += ESCAPES[next];
      breaks ||= next === "n";
      i++;
    } else if (c === "\\" && next === "r" && line.slice(i + 2, i + 4) === "\\n") {
      i++; // \r\n: the \n that follows makes the break
    } else {
      out += c;
    }
  }
  return breaks ? out : null;
}

/** How a line is coloured: a task result's, a warning's, or the recap's counts. */
export type Look = ResultStatus | "warning" | "recap";

/** One line of the output; key is set where a click shows or hides its line breaks. */
export interface OutputRow {
  text: string;
  key?: string;
  look?: Look;
}

/** An event's colour: its result, else a warning's or an error's from Ansible. */
function eventLook(e: JobEvent): Look | undefined {
  if (e.status) return e.status;
  if (e.event === "playbook_on_stats") return "recap";
  const first = e.stdout.trimStart();
  if (first.startsWith("[WARNING]") || first.startsWith("[DEPRECATION WARNING]")) return "warning";
  if (first.startsWith("[ERROR]") || first.startsWith("ERROR!")) return "failed";
  return undefined;
}

/** The events' output as lines, with the lines in expanded (keys of OutputRow) shown with their breaks. */
export function outputRows(events: JobEvent[], expanded: ReadonlySet<string>): OutputRow[] {
  const rows: OutputRow[] = [];
  for (const e of events) {
    if (!e.stdout) continue;
    const look = eventLook(e);
    e.stdout.split(/\r?\n/).forEach((text, i) => {
      const shown = showBreaks(text);
      if (shown === null) {
        rows.push({ text, look });
        return;
      }
      const key = `${e.counter}:${i}`;
      if (!expanded.has(key)) rows.push({ text, key, look });
      else for (const part of shown.split("\n")) rows.push({ text: part, key, look });
    });
  }
  return rows;
}

// ANSI colours, which the log viewer turns into classes (ansi-green-fg, …); job.css gives them the results' colours.
const ANSI: Record<Exclude<Look, "recap">, number> = {
  ok: 32,
  changed: 33,
  failed: 31,
  unreachable: 91,
  skipped: 34,
  ignored: 36,
  warning: 93,
};
const RECAP = /\b(ok|changed|unreachable|failed|skipped|rescued|ignored)=(\d+)/g;
const ESC = "\u001b";

function color(text: string, look: Exclude<Look, "recap">): string {
  return `${ESC}[${ANSI[look]}m${text}${ESC}[0m`;
}

/** A recap line as Ansible shows it: each count above 0 in its result's colour, the host in its worst one's. */
function paintRecap(text: string): string {
  const m = /^(\S+)(\s+:\s+)(.*)$/.exec(text);
  if (!m?.[3].match(RECAP)) return text;
  const counts = Object.fromEntries([...m[3].matchAll(RECAP)].map(([, k, n]) => [k, Number(n)]));
  const worst = (["unreachable", "failed", "changed"] as const).find((k) => counts[k] > 0) ?? "ok";
  const tally = m[3].replace(RECAP, (all, k: string, n: string) =>
    Number(n) > 0 && k !== "rescued" ? color(all, k as ResultStatus) : all,
  );
  return color(m[1], worst) + m[2] + tally;
}

/** A row's text with its colour for the log viewer. */
export function paint(row: OutputRow): string {
  if (!row.look || !row.text) return row.text;
  return row.look === "recap" ? paintRecap(row.text) : color(row.text, row.look);
}
