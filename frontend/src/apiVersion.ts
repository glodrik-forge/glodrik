// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The API's version, from each answer's X-Glodrik-Version. After an update, or when the load balancer sends this
// browser to a host on another version during a rolling update, it differs from this page's: the page then offers
// to reload. A development build never asks.
import { useSyncExternalStore } from "react";

const OWN = import.meta.env.DEV ? "" : String(import.meta.env.VITE_GLODRIK_VERSION ?? "");
const listeners = new Set<() => void>();
let seen = "";

/** The API's version when it isn't this page's own, else null. */
export function otherVersion(own: string, api: string): string | null {
  return own && api && own !== api ? api : null;
}

export function noteApiVersion(version: string | null): void {
  if (!version || version === seen) return;
  seen = version;
  for (const l of listeners) l();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** The version the API answers with, when this page is another one. */
export function useOtherApiVersion(): string | null {
  return useSyncExternalStore(subscribe, () => otherVersion(OWN, seen));
}
