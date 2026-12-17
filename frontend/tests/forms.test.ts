import { DateTime } from "luxon";
import { describe, expect, it } from "vitest";

import { eventFormSchema, eventFormToPayload, initialEventValues, type EventFormValues } from "@/components/events/event-form";
import { taskFormSchema, taskFormToPayload } from "@/components/tasks/task-form";
import type { Calendar } from "@/types";

const calendars: Calendar[] = [
  { id: "personal-id", name: "Personal", color: "#10b981", type: "personal", is_default: true, access_role: "owner", owner: null, share_count: 0 },
  { id: "work-id", name: "Work", color: "#4f46e5", type: "professional", is_default: false, access_role: "owner", owner: null, share_count: 0 },
];

const base: EventFormValues = {
  title: "Standup",
  allDay: false,
  startDate: "2027-01-15",
  startTime: "09:30",
  endDate: "2027-01-15",
  endTime: "10:00",
  calendarId: "work-id",
  categoryId: "",
  location: "",
  description: "",
  status: "confirmed",
  reminders: [10],
  attendees: [],
  rrule: "",
  videoMeeting: false,
};

const issues = (v: unknown) => {
  const r = eventFormSchema.safeParse(v);
  return r.success ? {} : Object.fromEntries(r.error.issues.map((i) => [i.path.join("."), i.message]));
};

describe("event form validation", () => {
  it("accepts a valid event", () => {
    expect(issues(base)).toEqual({});
  });

  it("requires a title", () => {
    expect(issues({ ...base, title: "   " })).toHaveProperty("title", "Title is required");
  });

  it("rejects an end before the start", () => {
    expect(issues({ ...base, endTime: "09:00" })).toHaveProperty("endTime", "End must be after start");
    expect(issues({ ...base, endDate: "2027-01-14" })).toHaveProperty("endTime");
  });

  it("validates all-day date order and ignores times", () => {
    expect(issues({ ...base, allDay: true, startTime: "", endTime: "" })).toEqual({});
    expect(issues({ ...base, allDay: true, endDate: "2027-01-14" })).toHaveProperty("endDate");
  });

  it("validates attendee emails", () => {
    expect(issues({ ...base, attendees: [{ email: "not-an-email", name: "" }] })).toHaveProperty("attendees.0.email");
  });
});

describe("event payload", () => {
  it("converts timed events to UTC in the user's zone", () => {
    const p = eventFormToPayload({ ...base, reminders: [30, 10, 10] }, "Asia/Kolkata");
    expect(p).toMatchObject({
      title: "Standup",
      start_at: "2027-01-15T04:00:00Z",
      end_at: "2027-01-15T04:30:00Z",
      all_day: false,
      timezone: "Asia/Kolkata",
      calendar_id: "work-id",
      category_id: null,
      reminders: [10, 30],
      location: null,
    });
  });

  it("sends all-day events as floating dates with an exclusive end", () => {
    const p = eventFormToPayload({ ...base, allDay: true, startDate: "2027-05-01", endDate: "2027-05-03" }, "Asia/Kolkata");
    expect(p.start_at).toBe("2027-05-01T00:00:00Z");
    expect(p.end_at).toBe("2027-05-04T00:00:00Z");
  });
});

describe("initial event values", () => {
  it("defaults to the next hour on the right calendar", () => {
    const now = DateTime.fromISO("2027-01-15T08:20:00Z");
    const v = initialEventValues({ tz: "UTC", calendars, defaultReminder: 15, now, defaults: { calendarType: "professional" } });
    expect(v).toMatchObject({ startDate: "2027-01-15", startTime: "09:00", endTime: "10:00", calendarId: "work-id", reminders: [15] });
  });

  it("uses a calendar selection", () => {
    const v = initialEventValues({
      tz: "Asia/Kolkata",
      calendars,
      defaultReminder: null,
      defaults: { start: "2027-01-15T14:00:00+05:30", end: "2027-01-15T15:30:00+05:30", allDay: false },
    });
    expect(v).toMatchObject({ startDate: "2027-01-15", startTime: "14:00", endTime: "15:30", calendarId: "personal-id", reminders: [] });
  });

  it("maps an all-day selection's exclusive end to an inclusive date", () => {
    const v = initialEventValues({
      tz: "UTC",
      calendars,
      defaultReminder: 10,
      defaults: { start: "2027-01-15", end: "2027-01-18", allDay: true },
    });
    expect(v).toMatchObject({ allDay: true, startDate: "2027-01-15", endDate: "2027-01-17", reminders: [] });
  });
});

describe("task form", () => {
  it("defaults a date-only due date to end of day in the user's zone", () => {
    const values = { title: " Report ", description: "", dueDate: "2027-02-01", dueTime: "", priority: "high", status: "pending", calendarId: "" } as const;
    expect(taskFormSchema.safeParse(values).success).toBe(true);
    expect(taskFormToPayload(values, "Asia/Kolkata")).toEqual({
      title: "Report",
      description: null,
      due_at: "2027-02-01T18:29:00Z",
      priority: "high",
      status: "pending",
      calendar_id: null,
    });
  });

  it("requires a date when a time is given", () => {
    const r = taskFormSchema.safeParse({ title: "x", description: "", dueDate: "", dueTime: "10:00", priority: "low", status: "pending", calendarId: "" });
    expect(r.success).toBe(false);
  });
});
