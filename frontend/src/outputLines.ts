// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import type { JobEvent } from "./api";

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

/** One line of the output; key is set where a click shows or hides its line breaks. */
export interface OutputRow {
  text: string;
  key?: string;
}

/** The events' output as lines, with the lines in expanded (keys of OutputRow) shown with their breaks. */
export function outputRows(events: JobEvent[], expanded: ReadonlySet<string>): OutputRow[] {
  const rows: OutputRow[] = [];
  for (const e of events) {
    if (!e.stdout) continue;
    e.stdout.split(/\r?\n/).forEach((text, i) => {
      const shown = showBreaks(text);
      if (shown === null) {
        rows.push({ text });
        return;
      }
      const key = `${e.counter}:${i}`;
      if (!expanded.has(key)) rows.push({ text, key });
      else for (const part of shown.split("\n")) rows.push({ text: part, key });
    });
  }
  return rows;
}
