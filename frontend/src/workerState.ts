// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

/** A worker's state as the topology shows it: its badge's health and word, and why (a tooltip). */

export interface WorkerState {
  online: boolean;
  state: "online" | "down" | "disabled";
  version: string | null;
  /** Too old for the API's version: it gets no work until it's updated (dispatch.py). */
  other_version?: boolean;
  down_reason: string | null;
  copies: { status: string }[];
}

export type WorkerHealth = "ok" | "warning" | "down" | "off";

const outdated = (w: WorkerState) => w.online && w.state === "online" && !!w.other_version;

export function workerHealth(w: WorkerState): WorkerHealth {
  if (!w.online || w.state === "down") return "down";
  if (w.state === "disabled") return "off";
  if (outdated(w)) return "warning";
  return w.copies.some((c) => c.status === "copying" || c.status === "failed") ? "warning" : "ok";
}

export function workerWord(w: WorkerState): string {
  if (!w.online) return "offline";
  return outdated(w) ? "too old" : w.state;
}

export function workerWhy(w: WorkerState): string | null {
  if (w.state === "down") return w.down_reason;
  if (outdated(w))
    return `It runs ${w.version ?? "an unknown version"}, too old for this Glodrik: it gets no jobs until it's updated.`;
  return null;
}
