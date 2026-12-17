import { DateTime } from "luxon";
import { z } from "zod";

import {
  addDays,
  allDayRange,
  allDayToUtc,
  localToUtcIso,
  rangeStrToUtc,
  utcToLocalParts,
} from "@/lib/datetime";
import type { Calendar, CalendarEvent, CalendarType, EventPayload, EventStatus } from "@/types";

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const TIME_RE = /^\d{2}:\d{2}$/;

export const eventFormSchema = z
  .object({
    title: z.string().trim().min(1, "Title is required").max(200, "Title is too long"),
    allDay: z.boolean(),
    startDate: z.string().regex(DATE_RE, "Pick a start date"),
    startTime: z.string(),
    endDate: z.string().regex(DATE_RE, "Pick an end date"),
    endTime: z.string(),
    calendarId: z.string().min(1, "Choose a calendar"),
    categoryId: z.string(),
    location: z.string().max(255, "Location is too long"),
    description: z.string().max(10000, "Description is too long"),
    status: z.enum(["confirmed", "tentative", "cancelled"]),
    reminders: z.array(z.number().int().min(0)).max(5, "At most 5 reminders"),
    attendees: z.array(z.object({ email: z.email("Invalid email"), name: z.string() })).max(100),
    /** RFC 5545 rule; "" = does not repeat. */
    rrule: z.string().max(500),
    /** Give the event a Meet Mind meeting. */
    videoMeeting: z.boolean(),
  })
  .superRefine((v, ctx) => {
    if (v.allDay) {
      if (v.endDate < v.startDate) ctx.addIssue({ code: "custom", path: ["endDate"], message: "End date is before start date" });
      return;
    }
    if (!TIME_RE.test(v.startTime)) ctx.addIssue({ code: "custom", path: ["startTime"], message: "Pick a start time" });
    if (!TIME_RE.test(v.endTime)) ctx.addIssue({ code: "custom", path: ["endTime"], message: "Pick an end time" });
    if (`${v.endDate}T${v.endTime}` < `${v.startDate}T${v.startTime}`) {
      ctx.addIssue({ code: "custom", path: ["endTime"], message: "End must be after start" });
    }
  });

export type EventFormValues = z.infer<typeof eventFormSchema>;

/** A pre-selected slot, e.g. from a calendar drag-select (FullCalendar strings). */
export interface EventDefaults {
  start?: string;
  end?: string;
  allDay?: boolean;
  calendarType?: CalendarType;
}

function pickCalendar(calendars: Calendar[], type?: CalendarType): string {
  return (
    (type && calendars.find((c) => c.type === type)?.id) ||
    calendars.find((c) => c.is_default)?.id ||
    calendars[0]?.id ||
    ""
  );
}

export function initialEventValues(opts: {
  event?: CalendarEvent | null;
  defaults?: EventDefaults;
  tz: string;
  calendars: Calendar[];
  defaultReminder: number | null;
  now?: DateTime;
}): EventFormValues {
  const { event, defaults, tz, calendars, defaultReminder } = opts;

  if (event) {
    let startDate: string, startTime: string, endDate: string, endTime: string;
    if (event.all_day) {
      const r = allDayRange(event);
      ({ startDate, endDate } = r);
      startTime = "09:00";
      endTime = "10:00";
    } else {
      ({ date: startDate, time: startTime } = utcToLocalParts(event.start_at, tz));
      ({ date: endDate, time: endTime } = utcToLocalParts(event.end_at, tz));
    }
    return {
      title: event.title,
      allDay: event.all_day,
      startDate,
      startTime,
      endDate,
      endTime,
      calendarId: event.calendar_id,
      categoryId: event.category_id ?? "",
      location: event.location ?? "",
      description: event.description ?? "",
      status: event.status,
      reminders: event.reminders.map((r) => r.minutes_before),
      attendees: event.attendees.map((a) => ({ email: a.email, name: a.name ?? "" })),
      rrule: event.rrule ?? "",
      videoMeeting: event.video_meeting ?? false,
    };
  }

  const allDay = !!defaults?.allDay;
  let startDate: string, startTime: string, endDate: string, endTime: string;
  if (defaults?.start && allDay) {
    startDate = defaults.start.slice(0, 10);
    const endExcl = defaults.end ? defaults.end.slice(0, 10) : addDays(startDate, 1);
    endDate = endExcl > startDate ? addDays(endExcl, -1) : startDate;
    startTime = "09:00";
    endTime = "10:00";
  } else if (defaults?.start) {
    const s = utcToLocalParts(rangeStrToUtc(defaults.start, tz), tz);
    const endIso = defaults.end
      ? rangeStrToUtc(defaults.end, tz)
      : DateTime.fromISO(rangeStrToUtc(defaults.start, tz)).plus({ hours: 1 }).toUTC().toISO()!;
    const e = utcToLocalParts(endIso, tz);
    ({ date: startDate, time: startTime } = s);
    ({ date: endDate, time: endTime } = e);
  } else {
    const base = (opts.now ?? DateTime.now()).setZone(tz).startOf("hour").plus({ hours: 1 });
    startDate = base.toISODate()!;
    startTime = base.toFormat("HH:mm");
    const end = base.plus({ hours: 1 });
    endDate = end.toISODate()!;
    endTime = end.toFormat("HH:mm");
  }

  return {
    title: "",
    allDay,
    startDate,
    startTime,
    endDate,
    endTime,
    calendarId: pickCalendar(calendars, defaults?.calendarType),
    categoryId: "",
    location: "",
    description: "",
    status: "confirmed" as EventStatus,
    reminders: !allDay && defaultReminder !== null ? [defaultReminder] : [],
    attendees: [],
    rrule: "",
    videoMeeting: false,
  };
}

export function eventFormToPayload(v: EventFormValues, tz: string): EventPayload {
  const times = v.allDay
    ? { start_at: allDayToUtc(v.startDate), end_at: allDayToUtc(addDays(v.endDate, 1)) }
    : { start_at: localToUtcIso(v.startDate, v.startTime, tz), end_at: localToUtcIso(v.endDate, v.endTime, tz) };
  return {
    title: v.title.trim(),
    description: v.description.trim() || null,
    location: v.location.trim() || null,
    ...times,
    all_day: v.allDay,
    timezone: tz,
    status: v.status,
    calendar_id: v.calendarId,
    category_id: v.categoryId || null,
    reminders: [...new Set(v.reminders)].sort((a, b) => a - b),
    attendees: v.attendees.map((a) => ({ email: a.email.trim(), name: a.name.trim() || null })),
    rrule: v.rrule.trim() || null,
    video_meeting: v.videoMeeting,
  };
}
