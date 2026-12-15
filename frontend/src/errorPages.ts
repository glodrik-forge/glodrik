// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The error pages' texts, which nginx's own pages share (errors.json, scripts/error-pages.mjs). */
import errors from "./errors.json";

export type ErrorCode = keyof typeof errors;
export type ErrorText = { title: string; text: string; reload?: boolean };

/** Failures that leave a page nothing to show: its error page instead of the page. */
const PAGE_STATUSES = new Set([403, 404, 500, 502, 503, 504]);

export function errorText(code: ErrorCode): ErrorText {
  return errors[code];
}

/** The heading: the status and its title, the maintenance page's title alone. */
export function errorHeading(code: ErrorCode): string {
  return code === "maintenance" ? errors[code].title : `${code} · ${errors[code].title}`;
}

/** The error page for a failed request, or null where the page shows the message itself. The proxy's maintenance
 * answer is a 503 with the maintenance text. */
export function errorPageCode(status: number | null, message: string | null): ErrorCode | null {
  if (status === null || !PAGE_STATUSES.has(status)) return null;
  if (status === 503 && message === errors.maintenance.text) return "maintenance";
  return String(status) as ErrorCode;
}

type Load = { status: number | null; error: string | null; reload: () => void };

/** The first of a page's main loads that failed with an error page: its code, and a reload of all of them. */
export function failedLoad(...loads: Load[]): { code: ErrorCode; retry: () => void } | null {
  for (const load of loads) {
    const code = errorPageCode(load.status, load.error);
    if (code)
      return {
        code,
        retry: () => {
          for (const l of loads) l.reload();
        },
      };
  }
  return null;
}
