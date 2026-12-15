// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api";

/** Loads data, reloads on demand; keeps the last data while reloading. status is the API's answer to a failure
 * (null for none, or no answer). */
export function useLoad<T>(load: (signal: AbortSignal) => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | undefined>();
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<number | null>(null);
  const [tick, setTick] = useState(0);
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  const run = useCallback(load, deps);
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  useEffect(() => {
    const ctl = new AbortController();
    run(ctl.signal).then(
      (d) => {
        setData(d);
        setError(null);
        setStatus(null);
      },
      (e) => {
        if (ctl.signal.aborted) return;
        setError(e instanceof Error ? e.message : String(e));
        setStatus(e instanceof ApiError ? e.status : null);
      },
    );
    return () => ctl.abort();
  }, [run, tick]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, status, reload };
}
