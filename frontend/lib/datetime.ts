import { DateTime } from "luxon";

import type { CalendarEvent, TimeFormat } from "@/types";

/**
 * Some browsers (notably Chrome) still report legacy canonical IDs from CLDR.
 * Map them to the current IANA names so users can find e.g. "Kolkata" or "Kyiv".
 */
const LEGACY_ZONES: Record<string, string> = {
  "Asia/Calcutta": "Asia/Kolkata",
  "Asia/Katmandu": "Asia/Kathmandu",
  "Asia/Saigon": "Asia/Ho_Chi_Minh",
  "Asia/Rangoon": "Asia/Yangon",
  "Europe/Kiev": "Europe/Kyiv",
  "America/Godthab": "America/Nuuk",
  "Atlantic/Faeroe": "Atlantic/Faroe",
  "Pacific/Enderbury": "Pacific/Kanton",
  "Pacific/Truk": "Pacific/Chuuk",
  "Pacific/Ponape": "Pacific/Pohnpei",
  "America/Buenos_Aires": "America/Argentina/Buenos_Aires",
  "America/Indianapolis": "America/Indiana/Indianapolis",
  "America/Louisville": "America/Kentucky/Louisville",
};

export const normalizeTimeZone = (tz: string) => LEGACY_ZONES[tz] ?? tz;

export const browserTimeZone = () =>
  typeof Intl !== "undefined" ? normalizeTimeZone(Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC") : "UTC";

export function allTimeZones(): string[] {
  let zones: string[] = [];
  try {
    zones = (Intl as unknown as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf?.("timeZone") ?? [];
  } catch {
    /* ignore */
  }
  return [...new Set(["UTC", ...zones.map(normalizeTimeZone)])].sort((a, b) =>
    a === "UTC" ? -1 : b === "UTC" ? 1 : a.localeCompare(b),
  );
}

/** Local wall-clock date ("YYYY-MM-DD") + time ("HH:mm") in `tz` -> UTC ISO string. */
export function localToUtcIso(date: string, time: string, tz: string): string {
  const dt = DateTime.fromISO(`${date}T${time}`, { zone: tz });
  if (!dt.isValid) throw new Error(`Invalid date/time: ${date} ${time}`);
  return dt.toUTC().toISO({ suppressMilliseconds: true })!;
}

/** UTC ISO -> local wall-clock parts in `tz`. */
export function utcToLocalParts(iso: string, tz: string): { date: string; time: string } {
  const dt = DateTime.fromISO(iso, { setZone: true }).setZone(tz);
  return { date: dt.toISODate()!, time: dt.toFormat("HH:mm") };
}

/** Floating all-day date: "YYYY-MM-DD" -> stored UTC midnight. */
export const allDayToUtc = (date: string) => `${date}T00:00:00Z`;

/** Stored all-day start/end (UTC midnights, end exclusive) -> inclusive local dates. */
export function allDayRange(event: Pick<CalendarEvent, "start_at" | "end_at">) {
  const start = DateTime.fromISO(event.start_at, { zone: "utc" });
  const endExcl = DateTime.fromISO(event.end_at, { zone: "utc" });
  const endIncl = endExcl.minus({ days: 1 });
  return {
    startDate: start.toISODate()!,
    endDate: (endIncl < start ? start : endIncl).toISODate()!,
  };
}

export const addDays = (date: string, days: number) =>
  DateTime.fromISO(date, { zone: "utc" }).plus({ days }).toISODate()!;

/**
 * Parse a FullCalendar selection/range string (may be date-only or carry an offset)
 * into an absolute ISO instant. Date-only strings are interpreted in `tz`.
 */
export function rangeStrToUtc(str: string, tz: string): string {
  const dt = str.includes("T") ? DateTime.fromISO(str, { setZone: true }) : DateTime.fromISO(str, { zone: tz });
  return dt.toUTC().toISO({ suppressMilliseconds: true })!;
}

export function timeFmt(format: TimeFormat) {
  return format === "24h" ? "HH:mm" : "h:mm a";
}

export function formatTime(iso: string, tz: string, format: TimeFormat) {
  return DateTime.fromISO(iso, { setZone: true }).setZone(tz).toFormat(timeFmt(format));
}

export function formatDate(iso: string, tz: string, fmt = "ccc, d LLL yyyy") {
  return DateTime.fromISO(iso, { setZone: true }).setZone(tz).toFormat(fmt);
}

export function formatDateTime(iso: string, tz: string, format: TimeFormat) {
  return DateTime.fromISO(iso, { setZone: true }).setZone(tz).toFormat(`ccc d LLL, ${timeFmt(format)}`);
}

export function formatEventWhen(event: CalendarEvent, tz: string, format: TimeFormat): string {
  if (event.all_day) {
    const { startDate, endDate } = allDayRange(event);
    const s = DateTime.fromISO(startDate).toFormat("ccc d LLL");
    return startDate === endDate ? `${s} · All day` : `${s} – ${DateTime.fromISO(endDate).toFormat("ccc d LLL")} · All day`;
  }
  const start = DateTime.fromISO(event.start_at, { setZone: true }).setZone(tz);
  const end = DateTime.fromISO(event.end_at, { setZone: true }).setZone(tz);
  const tf = timeFmt(format);
  if (start.hasSame(end, "day")) {
    return `${start.toFormat("ccc d LLL")} · ${start.toFormat(tf)} – ${end.toFormat(tf)}`;
  }
  return `${start.toFormat(`ccc d LLL, ${tf}`)} – ${end.toFormat(`ccc d LLL, ${tf}`)}`;
}

/** Local date key ("YYYY-MM-DD") on which an event starts, for grouping. */
export function eventDayKey(event: CalendarEvent, tz: string) {
  if (event.all_day) return allDayRange(event).startDate;
  return DateTime.fromISO(event.start_at, { setZone: true }).setZone(tz).toISODate()!;
}

export function todayIn(tz: string) {
  return DateTime.now().setZone(tz).toISODate()!;
}

export function relativeTime(iso: string) {
  return DateTime.fromISO(iso).toRelative() ?? "";
}

export function isOverdue(iso: string | null) {
  return !!iso && DateTime.fromISO(iso) < DateTime.now();
}

export const REMINDER_OPTIONS: { value: number; label: string }[] = [
  { value: 0, label: "At start" },
  { value: 5, label: "5 min" },
  { value: 10, label: "10 min" },
  { value: 15, label: "15 min" },
  { value: 30, label: "30 min" },
  { value: 60, label: "1 hour" },
  { value: 120, label: "2 hours" },
  { value: 1440, label: "1 day" },
  { value: 10080, label: "1 week" },
];

export function reminderLabel(minutes: number) {
  const opt = REMINDER_OPTIONS.find((o) => o.value === minutes);
  if (opt) return minutes === 0 ? opt.label : `${opt.label} before`;
  if (minutes % 1440 === 0) return `${minutes / 1440} days before`;
  if (minutes % 60 === 0) return `${minutes / 60} hours before`;
  return `${minutes} min before`;
}
