/**
 * RFC 5545 recurrence rules for the event form: presets, a structured editor model,
 * and human-readable descriptions. The backend validates and normalizes every rule.
 */
import { DateTime } from "luxon";

import type { CalendarEvent } from "@/types";

export type Freq = "DAILY" | "WEEKLY" | "MONTHLY" | "YEARLY";
export type Weekday = "MO" | "TU" | "WE" | "TH" | "FR" | "SA" | "SU";
export type RepeatPreset = "none" | "daily" | "weekdays" | "weekly" | "monthly" | "yearly" | "custom";
export type RepeatEnd = "never" | "count" | "until";

export const WEEKDAYS: Weekday[] = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"];
const WEEKDAY_SHORT: Record<Weekday, string> = { MO: "Mon", TU: "Tue", WE: "Wed", TH: "Thu", FR: "Fri", SA: "Sat", SU: "Sun" };
const WEEKDAY_LONG: Record<Weekday, string> = {
  MO: "Monday", TU: "Tuesday", WE: "Wednesday", TH: "Thursday", FR: "Friday", SA: "Saturday", SU: "Sunday",
};
const ORDINAL: Record<string, string> = { "1": "first", "2": "second", "3": "third", "4": "fourth", "5": "fifth", "-1": "last" };
const UNIT: Record<Freq, string> = { DAILY: "day", WEEKLY: "week", MONTHLY: "month", YEARLY: "year" };
const ADVERB: Record<Freq, string> = { DAILY: "Daily", WEEKLY: "Weekly", MONTHLY: "Monthly", YEARLY: "Annually" };
const WORKWEEK = "MO,TU,WE,TH,FR";

export interface RecurrenceSpec {
  freq: Freq;
  interval: number;
  /** Weekly: the days it repeats on. */
  byDay: Weekday[];
  /** Monthly: same day number, or same weekday position (e.g. 2nd Tuesday). */
  monthlyBy: "day" | "weekday";
  end: RepeatEnd;
  count: number;
  /** Local date (yyyy-MM-dd) of the last possible occurrence. */
  until: string;
}

// ---------------------------------------------------------------------------
// Parsing helpers
// ---------------------------------------------------------------------------
export function ruleParts(rule: string | null | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  if (!rule) return out;
  for (const chunk of rule.replace(/^RRULE:/i, "").split(";")) {
    const [k, v] = chunk.split("=");
    if (k && v !== undefined) out[k.trim().toUpperCase()] = v.trim().toUpperCase();
  }
  return out;
}

const startDT = (startDate: string) => DateTime.fromISO(startDate, { zone: "utc" });

export function weekdayOf(startDate: string): Weekday {
  return WEEKDAYS[startDT(startDate).weekday - 1];
}

/** Position of the start date's weekday in its month: 1..4, or -1 when it's the last one. */
export function weekdayPosition(startDate: string): number {
  const d = startDT(startDate);
  if (d.plus({ weeks: 1 }).month !== d.month) return -1;
  return Math.ceil(d.day / 7);
}

/** UNTIL (UTC instant or date) -> local date string. */
export function untilToLocalDate(until: string, tz: string): string {
  if (/^\d{8}$/.test(until)) return DateTime.fromFormat(until, "yyyyMMdd").toISODate()!;
  const utc = DateTime.fromFormat(until.replace(/Z$/, ""), "yyyyMMdd'T'HHmmss", { zone: "utc" });
  return utc.setZone(tz).toISODate()!;
}

// ---------------------------------------------------------------------------
// Presets
// ---------------------------------------------------------------------------
export function presetRule(preset: RepeatPreset, startDate: string): string | null {
  switch (preset) {
    case "daily":
      return "FREQ=DAILY";
    case "weekdays":
      return `FREQ=WEEKLY;BYDAY=${WORKWEEK}`;
    case "weekly":
      return `FREQ=WEEKLY;BYDAY=${weekdayOf(startDate)}`;
    case "monthly":
      return `FREQ=MONTHLY;BYMONTHDAY=${startDT(startDate).day}`;
    case "yearly":
      return "FREQ=YEARLY";
    default:
      return null;
  }
}

export function presetLabel(preset: RepeatPreset, startDate: string): string {
  const d = startDT(startDate);
  switch (preset) {
    case "none":
      return "Does not repeat";
    case "daily":
      return "Daily";
    case "weekdays":
      return "Every weekday (Mon–Fri)";
    case "weekly":
      return `Weekly on ${WEEKDAY_LONG[weekdayOf(startDate)]}`;
    case "monthly":
      return `Monthly on day ${d.day}`;
    case "yearly":
      return `Annually on ${d.toFormat("LLLL d")}`;
    case "custom":
      return "Custom…";
  }
}

export function detectPreset(rule: string | null | undefined, startDate: string): RepeatPreset {
  if (!rule) return "none";
  for (const p of ["daily", "weekdays", "weekly", "monthly", "yearly"] as RepeatPreset[]) {
    if (rule === presetRule(p, startDate)) return p;
  }
  return "custom";
}

/** Re-anchor a preset rule after the start date moves (e.g. weekly on the new weekday). */
export function reanchorRule(rule: string | null, oldStart: string, newStart: string): string | null {
  const preset = detectPreset(rule, oldStart);
  if (preset === "none" || preset === "custom") return rule;
  return presetRule(preset, newStart);
}

// ---------------------------------------------------------------------------
// Structured editor model
// ---------------------------------------------------------------------------
export function defaultSpec(startDate: string): RecurrenceSpec {
  return {
    freq: "WEEKLY",
    interval: 1,
    byDay: [weekdayOf(startDate)],
    monthlyBy: "day",
    end: "never",
    count: 10,
    until: startDT(startDate).plus({ months: 3 }).toISODate()!,
  };
}

export function specFromRule(rule: string | null | undefined, startDate: string, tz: string): RecurrenceSpec {
  const spec = defaultSpec(startDate);
  const p = ruleParts(rule);
  if (!p.FREQ) return spec;
  spec.freq = (["DAILY", "WEEKLY", "MONTHLY", "YEARLY"].includes(p.FREQ) ? p.FREQ : "WEEKLY") as Freq;
  spec.interval = Math.max(1, Number(p.INTERVAL ?? 1) || 1);
  if (spec.freq === "WEEKLY" && p.BYDAY) {
    const days = p.BYDAY.split(",").filter((d): d is Weekday => WEEKDAYS.includes(d as Weekday));
    if (days.length) spec.byDay = days;
  }
  if (spec.freq === "MONTHLY" && p.BYDAY) spec.monthlyBy = "weekday";
  if (p.COUNT) {
    spec.end = "count";
    spec.count = Number(p.COUNT);
  } else if (p.UNTIL) {
    spec.end = "until";
    spec.until = untilToLocalDate(p.UNTIL, tz);
  }
  return spec;
}

export function buildRule(spec: RecurrenceSpec, startDate: string): string {
  const parts: string[] = [`FREQ=${spec.freq}`];
  if (spec.interval > 1) parts.push(`INTERVAL=${Math.floor(spec.interval)}`);
  if (spec.freq === "WEEKLY") {
    const days = spec.byDay.length ? spec.byDay : [weekdayOf(startDate)];
    parts.push(`BYDAY=${WEEKDAYS.filter((d) => days.includes(d)).join(",")}`);
  }
  if (spec.freq === "MONTHLY") {
    if (spec.monthlyBy === "weekday") parts.push(`BYDAY=${weekdayPosition(startDate)}${weekdayOf(startDate)}`);
    else parts.push(`BYMONTHDAY=${startDT(startDate).day}`);
  }
  if (spec.end === "count") parts.push(`COUNT=${Math.min(1000, Math.max(1, Math.floor(spec.count)))}`);
  // A date-only UNTIL means "through the end of that day" in the event's time zone.
  if (spec.end === "until" && spec.until) parts.push(`UNTIL=${spec.until.replace(/-/g, "")}`);
  return parts.join(";");
}

// ---------------------------------------------------------------------------
// Description
// ---------------------------------------------------------------------------
export function describeRule(rule: string | null | undefined, opts: { startDate?: string; tz?: string } = {}): string {
  const p = ruleParts(rule);
  if (!p.FREQ) return "Does not repeat";
  const freq = p.FREQ as Freq;
  const interval = Number(p.INTERVAL ?? 1) || 1;
  let text = interval === 1 ? ADVERB[freq] ?? "Repeats" : `Every ${interval} ${UNIT[freq]}s`;

  if (freq === "WEEKLY" && p.BYDAY) {
    if (p.BYDAY === WORKWEEK && interval === 1) text = "Every weekday";
    else text += ` on ${p.BYDAY.split(",").map((d) => WEEKDAY_SHORT[d as Weekday] ?? d).join(", ")}`;
  } else if (freq === "MONTHLY" && p.BYMONTHDAY) {
    text += ` on day ${p.BYMONTHDAY}`;
  } else if (freq === "MONTHLY" && p.BYDAY) {
    const m = /^([+-]?\d)?([A-Z]{2})$/.exec(p.BYDAY);
    const pos = m?.[1] ?? p.BYSETPOS;
    if (m && pos) text += ` on the ${ORDINAL[pos.replace("+", "")] ?? pos} ${WEEKDAY_LONG[m[2] as Weekday] ?? m[2]}`;
  } else if (freq === "YEARLY" && opts.startDate) {
    text += ` on ${startDT(opts.startDate).toFormat("LLL d")}`;
  }

  if (p.COUNT) text += `, ${p.COUNT} time${p.COUNT === "1" ? "" : "s"}`;
  else if (p.UNTIL) {
    const d = untilToLocalDate(p.UNTIL, opts.tz ?? "UTC");
    text += `, until ${DateTime.fromISO(d).toFormat("d LLL yyyy")}`;
  }
  return text;
}

// ---------------------------------------------------------------------------
// Occurrence identity
// ---------------------------------------------------------------------------
/** "YYYYMMDDTHHmmssZ" in UTC: identifies an occurrence within its series. */
export function occurrenceKey(iso: string): string {
  return DateTime.fromISO(iso, { zone: "utc" }).toFormat("yyyyMMdd'T'HHmmss'Z'");
}

/** True for an instance of a series (generated or individually edited), as opposed to the series itself. */
export const isOccurrence = (e: Pick<CalendarEvent, "is_recurring" | "original_start_at">) =>
  e.is_recurring && !!e.original_start_at;

export const seriesIdOf = (e: Pick<CalendarEvent, "id" | "recurring_event_id">) => e.recurring_event_id ?? e.id;
