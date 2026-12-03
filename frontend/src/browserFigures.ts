// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** What this browser saw (docs: design/observability.md, "What's measured"): the page's load, the API calls' times
 * and the calls that failed (a server error or no answer). Sent to POST /api/browser every minute while signed in
 * and something happened; the API keeps them as its own figures, shown on the topology's Clients graphs. */

const EVERY_MS = 60_000;
const MAX_CALLS = 500; // the API takes no more per report

let pageLoads: number[] = [];
let calls: number[] = [];
let failed = 0;

/** An API call that got an answer: its time, or a failure for a server error. */
export function noteCall(seconds: number, status: number): void {
  if (status >= 500) failed++;
  else if (calls.length < MAX_CALLS) calls.push(seconds);
}

/** An API call without an answer (the network or the server away), not one the page called off itself. */
export function noteNoAnswer(): void {
  failed++;
}

/** The report since the last one, or null when nothing happened; starts the next. */
export function takeReport(): { page_loads: number[]; calls: number[]; failed: number } | null {
  if (!pageLoads.length && !calls.length && !failed) return null;
  const out = { page_loads: pageLoads, calls, failed };
  pageLoads = [];
  calls = [];
  failed = 0;
  return out;
}

function notePageLoad(): void {
  const nav = performance.getEntriesByType?.("navigation")[0] as
    | PerformanceNavigationTiming
    | undefined;
  if (nav && nav.loadEventEnd > 0) pageLoads.push(nav.loadEventEnd / 1000);
}

/** Starts reporting: send(report) posts one (see api.ts), signedIn() whether to. */
export function startReporting(
  send: (report: object) => Promise<unknown>,
  signedIn: () => boolean,
): void {
  if (document.readyState === "complete") setTimeout(notePageLoad, 0);
  else window.addEventListener("load", () => setTimeout(notePageLoad, 0), { once: true });
  setInterval(() => {
    if (!signedIn()) return;
    const report = takeReport();
    if (report) send(report).catch(() => undefined);
  }, EVERY_MS);
}
