import { DateTime } from "luxon";

export type PeriodKey = "this_week" | "last_week" | "last_30" | "this_month" | "last_month" | "last_90";

export const PERIODS: { key: PeriodKey; label: string }[] = [
  { key: "this_week", label: "This week" },
  { key: "last_week", label: "Last week" },
  { key: "this_month", label: "This month" },
  { key: "last_month", label: "Last month" },
  { key: "last_30", label: "Last 30 days" },
  { key: "last_90", label: "Last 90 days" },
];

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** [start, end) of a named period in the user's zone, as UTC ISO strings. */
export function periodRange(key: PeriodKey, tz: string, weekStart: number, now: DateTime = DateTime.now()) {
  const today = now.setZone(tz).startOf("day");
  // Luxon weeks start on Monday; shift for Sunday-first users.
  const weekBegin = weekStart === 0 ? today.minus({ days: today.weekday % 7 }) : today.startOf("week");
  const ranges: Record<PeriodKey, [DateTime, DateTime]> = {
    this_week: [weekBegin, weekBegin.plus({ weeks: 1 })],
    last_week: [weekBegin.minus({ weeks: 1 }), weekBegin],
    this_month: [today.startOf("month"), today.startOf("month").plus({ months: 1 })],
    last_month: [today.startOf("month").minus({ months: 1 }), today.startOf("month")],
    last_30: [today.minus({ days: 29 }), today.plus({ days: 1 })],
    last_90: [today.minus({ days: 89 }), today.plus({ days: 1 })],
  };
  const [s, e] = ranges[key];
  return { start: s.toUTC().toISO()!, end: e.toUTC().toISO()! };
}
