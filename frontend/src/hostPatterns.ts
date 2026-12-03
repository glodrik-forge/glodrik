// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A template's delegate hosts are Ansible host patterns, as the API checks them (schemas._host_pattern): names,
// groups, wildcards, ~regex, ! and &. Ansible resolves them in the job's EE.

/** Characters that make an entry a pattern rather than a host or group name. */
const PATTERN_CHARS = /[*?[\]~!&:]/;
export const IMPLICIT_GROUPS = ["all", "ungrouped", "localhost"];

export const isHostPattern = (v: string) => PATTERN_CHARS.test(v);

/** The problem with a typed entry, or null. Plain names come from the select, so a typed one must be a pattern
 * (or a name the select doesn't offer, which the API rejects if the inventory lacks it). */
export function checkHostPattern(v: string): string | null {
  if (/[\s,]/.test(v)) return "One pattern per entry: no spaces or commas (use : to combine)";
  if (v.startsWith("-")) return "A pattern can't start with -";
  if (v.length > 255) return "At most 255 characters";
  if (v.startsWith("~")) {
    try {
      new RegExp(v.slice(1));
    } catch {
      return "Not a valid regular expression";
    }
  }
  return null;
}
