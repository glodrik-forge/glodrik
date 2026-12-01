// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { useEffect, useEffectEvent } from "react";

export const LIVE_REFRESH_MS = 15000;
export const SYNC_REFRESH_MS = 2000;

/** Refresh while live updates are enabled and the page is visible. */
export function useLiveRefresh(active: boolean, interval: number, refresh: () => void) {
  const onRefresh = useEffectEvent(refresh);
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => {
      if (!document.hidden) onRefresh();
    }, interval);
    return () => clearInterval(timer);
  }, [active, interval]);
}
