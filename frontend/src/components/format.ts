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
export const ZONES = (() => { try { return Intl.supportedValuesOf("timeZone"); } catch { return [TIME_ZONE]; } })();

export function formatTime(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "medium" });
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
  return new Date(iso).toLocaleDateString(undefined, { dateStyle: "medium" });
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
  return new Date(iso).toLocaleDateString(undefined, { dateStyle: "medium" });
}

/** "830 B", "12 kB", "3.4 MB". */
export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} kB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
