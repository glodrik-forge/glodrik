// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Host requests' rules for client certificates (the API's host_requests.py): which field of the certificate names
// the host and what it must say, with the host's variables as {{ name }}.

import type { HostMatchRule } from "./api";

export const MATCH_FIELDS: Record<HostMatchRule["field"], string> = {
  san_dns: "Subject alternative name: DNS",
  san_ip: "Subject alternative name: IP address",
  subject_cn: "Subject: common name",
};

export const DEFAULT_RULE: HostMatchRule = { field: "san_dns", value: "{{ inventory_hostname }}" };

export const MAX_RULES = 10;

const VARIABLE = /\{\{\s*[A-Za-z_][A-Za-z0-9_]*\s*\}\}/g;

/** What's wrong with a rule's value, as the API checks it: text with variables as {{ name }}, nothing else of
 * Jinja; null if it's fine. */
export function ruleValueProblem(value: string): string | null {
  if (!value.trim()) return "Enter what the certificate must say.";
  if (value.length > 253) return "At most 253 characters.";
  const rest = value.replace(VARIABLE, "");
  if (/\{\{|\}\}|\{%|%\}|\{#|#\}/.test(rest)) {
    return "Only variables as {{ name }}, without filters or expressions.";
  }
  return null;
}
