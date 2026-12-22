// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import type { JobHost } from "./api";

/** The hosts a relaunch on failed hosts runs on: those that failed or were unreachable, by name. */
export function failedHosts(hosts: JobHost[]): string[] {
  return hosts
    .filter((h) => h.failed > 0 || h.unreachable > 0)
    .map((h) => h.host)
    .sort();
}

/** Host names for a short description: the first few, then how many more. */
export function hostList(names: string[], shown = 3): string {
  if (names.length <= shown) return names.join(", ");
  return `${names.slice(0, shown).join(", ")} and ${names.length - shown} more`;
}
