// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState } from "react";
import { api, type Job, type Project } from "../api";

export function useSync(onDone: () => void) {
  const [error, setError] = useState<string | null>(null);
  async function sync(p: Project) {
    setError(null);
    try {
      await api.post<Job>(`/projects/${p.id}/sync`, {});
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }
  return { sync, error };
}
