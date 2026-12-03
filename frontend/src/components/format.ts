// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The viewer's time zone: days in charts and lists are its days. */
export const TIME_ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;

/** Today and the preceding days in local time, through the next full minute. */
export function recentDays(days: number, now: number) {
  const end = Math.ceil(now / 60e3) * 60e3;
  const first = new Date(end - 1);
  first.setDate(first.getDate() - (days - 1));
  first.setHours(0, 0, 0, 0);
  return { start: first.getTime(), end };
}
/** The browser's IANA time zones, for choosing one (schedules, notifiers). */
export const ZONES = (() => {
  try {
    return Intl.supportedValuesOf("timeZone");
  } catch {
    return [TIME_ZONE];
  }
})();

/** How dates and times read everywhere (GLODRIK_DATE_FORMAT, from /me; later the user's own choice):
 * iso 2026-11-28 15:00, eu 28.11.2026 15:00, uk 28/11/2026 15:00, us 11/28/2026 3:00 PM. Every date in the UI goes
 * through the functions below, so none can differ. */
export type DateFormat = "iso" | "eu" | "uk" | "us";
export const DATE_FORMATS: DateFormat[] = ["iso", "eu", "uk", "us"];
let FORMAT: DateFormat = "iso";
export function setDateFormat(name: string | undefined) {
  if (DATE_FORMATS.includes(name as DateFormat)) FORMAT = name as DateFormat;
}
export const dateFormat = () => FORMAT;

type When = Date | number | string;
interface Parts {
  year: string;
  month: string;
  day: string;
  hour: string;
  minute: string;
  second: string;
  weekday: string;
}
const partsFormats = new Map<string, Intl.DateTimeFormat>();
/** The parts of a moment in a time zone (the browser's by default), as two-digit numbers and a short weekday. */
function parts(when: When, zone?: string): Parts {
  const key = zone ?? "";
  let f = partsFormats.get(key);
  if (!f) {
    f = new Intl.DateTimeFormat("en-US", {
      timeZone: zone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hourCycle: "h23",
      weekday: "short",
    });
    partsFormats.set(key, f);
  }
  return Object.fromEntries(
    f.formatToParts(new Date(when)).map((p) => [p.type, p.value]),
  ) as unknown as Parts;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

interface DateOptions {
  zone?: string;
  weekday?: boolean;
  year?: boolean;
}
/** "2026-11-28"; without the year "Nov-28"; with the weekday "Sat 2026-11-28". */
export function formatDate(
  when: When,
  { zone, weekday = false, year = true }: DateOptions = {},
): string {
  const p = parts(when, zone);
  const text = {
    iso: year ? `${p.year}-${p.month}-${p.day}` : `${MONTHS[Number(p.month) - 1]}-${p.day}`, // "11-28" reads oddly
    eu: year ? `${p.day}.${p.month}.${p.year}` : `${p.day}.${p.month}.`,
    uk: year ? `${p.day}/${p.month}/${p.year}` : `${p.day}/${p.month}`,
    us: year ? `${p.month}/${p.day}/${p.year}` : `${p.month}/${p.day}`,
  }[FORMAT];
  return weekday ? `${p.weekday} ${text}` : text;
}

/** "15:00" ("3:00 PM" in us), with seconds "15:00:07". */
export function formatClock(
  when: When,
  { zone, seconds = false }: { zone?: string; seconds?: boolean } = {},
): string {
  const p = parts(when, zone);
  const tail = seconds ? `:${p.second}` : "";
  if (FORMAT !== "us") return `${p.hour}:${p.minute}${tail}`;
  const h = Number(p.hour);
  return `${h % 12 || 12}:${p.minute}${tail} ${h < 12 ? "AM" : "PM"}`;
}

/** An hour of the day as an axis shows it: "03" (with minutes "03:00"), "3 AM" in us. */
export function formatHour(h: number, { minutes = false }: { minutes?: boolean } = {}): string {
  if (FORMAT === "us") return `${h % 12 || 12} ${h < 12 ? "AM" : "PM"}`;
  const hh = String(h).padStart(2, "0");
  return minutes ? `${hh}:00` : hh;
}

/** "2026-11-28 15:00"; the options of both. */
export function formatDateTime(when: When, opts: DateOptions & { seconds?: boolean } = {}): string {
  return `${formatDate(when, opts)} ${formatClock(when, opts)}`;
}

/** "2026-11-22 – 2026-11-28", one date if both are the same day. */
export function formatDateRange(from: When, to: When): string {
  const a = formatDate(from),
    b = formatDate(to);
  return a === b ? a : `${a} – ${b}`;
}

/** A date field's pattern, as the user types it: "YYYY-MM-DD", "DD.MM.YYYY", … */
export function datePattern(): string {
  return { iso: "YYYY-MM-DD", eu: "DD.MM.YYYY", uk: "DD/MM/YYYY", us: "MM/DD/YYYY" }[FORMAT];
}
/** A typed date as YYYY-MM-DD, null if it isn't one; and back. */
export function parseDate(text: string): string | null {
  const m = text.trim().match(/^(\d{1,4})[-./](\d{1,2})[-./](\d{1,4})$/);
  if (!m) return null;
  const [a, b, c] = [m[1]!, m[2]!, m[3]!];
  const [y, mo, d] = FORMAT === "iso" ? [a, b, c] : FORMAT === "us" ? [c, a, b] : [c, b, a];
  if (y.length !== 4) return null;
  const iso = `${y}-${mo.padStart(2, "0")}-${d.padStart(2, "0")}`;
  const date = new Date(`${iso}T12:00:00`);
  return Number.isNaN(date.getTime()) || date.getDate() !== Number(d) ? null : iso;
}
export const dateText = (iso: string) => (iso ? formatDate(`${iso}T12:00:00`) : "");

/** A moment, date and time, as everywhere: "2026-11-28 15:00". */
export function formatTime(iso: string | null | undefined): string {
  if (!iso) return "";
  return formatDateTime(iso);
}

export function formatDuration(start: string | null, end: string | null, now = Date.now()): string {
  if (!start) return "";
  const ms = (end ? Date.parse(end) : now) - Date.parse(start);
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${s % 60}s`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}

/** Seconds as "850 ms", "4.2 s" or "3m 5s". */
export function formatSeconds(s: number | null | undefined): string {
  if (s === null || s === undefined) return "";
  if (s < 1) return `${Math.round(s * 1000)} ms`;
  if (s < 60) return `${s.toFixed(1)} s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${Math.round(s % 60)}s`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}

/** How long ago: "just now", "5 min ago", "3 h ago", "2 days ago"; older than a month as a date. */
export function formatAgo(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "";
  const s = Math.max(0, Math.round((now - Date.parse(iso)) / 1000));
  if (s < 60) return "just now";
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} min ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h} h ago`;
  const d = Math.floor(h / 24);
  if (d < 31) return d === 1 ? "yesterday" : `${d} days ago`;
  return formatDate(iso);
}

/** A time to come: "in 5 min", "in 3 h", "tomorrow", "in 4 days", then the date. */
export function formatIn(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "";
  const s = Math.round((Date.parse(iso) - now) / 1000);
  if (s < 60) return "now";
  const m = Math.floor(s / 60);
  if (m < 60) return `in ${m} min`;
  const h = Math.floor(m / 60);
  if (h < 24) return `in ${h} h`;
  const d = Math.floor(h / 24);
  if (d < 31) return d === 1 ? "tomorrow" : `in ${d} days`;
  return formatDate(iso);
}

/** "830 B", "12 kB", "3.4 MB". */
export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} kB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
