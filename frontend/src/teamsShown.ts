// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Whether the folder trees, their lists and the places' labels show teams (on by default). Hiding them is for
// organizations where one team does all the work: the layer stays, the UI just leaves it out. Remembered in this
// browser; every component that asks follows a change at once.
import { useSyncExternalStore } from "react";

const STORE = "glodrik.teams.hidden";
const listeners = new Set<() => void>();

function read(): boolean {
  try {
    return localStorage.getItem(STORE) !== "1";
  } catch {
    return true;
  }
}

let shown = read();

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function setTeamsShown(show: boolean) {
  shown = show;
  try {
    localStorage.setItem(STORE, show ? "0" : "1");
  } catch {
    /* the choice just isn't remembered */
  }
  for (const l of listeners) l();
}

/** Whether teams are shown in trees and places. */
export function useTeamsShown(): boolean {
  return useSyncExternalStore(subscribe, () => shown);
}
