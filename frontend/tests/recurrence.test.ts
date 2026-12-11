import { describe, expect, it } from "vitest";

import { shiftSeriesPayload } from "@/lib/event-actions";
import {
  buildRule,
  describeRule,
  detectPreset,
  isOccurrence,
  occurrenceKey,
  presetLabel,
  presetRule,
  reanchorRule,
  seriesIdOf,
  specFromRule,
  untilToLocalDate,
  weekdayPosition,
} from "@/lib/recurrence";
import type { CalendarEvent, EventPayload } from "@/types";

// 2027-01-15 is a Friday (the third Friday of January).
const FRI = "2027-01-15";

describe("presets", () => {
  it("anchors weekly / monthly presets on the start date", () => {
    expect(presetRule("weekly", FRI)).toBe("FREQ=WEEKLY;BYDAY=FR");
    expect(presetRule("monthly", FRI)).toBe("FREQ=MONTHLY;BYMONTHDAY=15");
    expect(presetRule("weekdays", FRI)).toBe("FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR");
    expect(presetRule("none", FRI)).toBeNull();
    expect(presetLabel("weekly", FRI)).toBe("Weekly on Friday");
    expect(presetLabel("yearly", FRI)).toBe("Annually on January 15");
  });

  it("detects presets and falls back to custom", () => {
    expect(detectPreset("", FRI)).toBe("none");
    expect(detectPreset("FREQ=WEEKLY;BYDAY=FR", FRI)).toBe("weekly");
    expect(detectPreset("FREQ=WEEKLY;BYDAY=MO", FRI)).toBe("custom");
    expect(detectPreset("FREQ=DAILY;COUNT=5", FRI)).toBe("custom");
  });

  it("re-anchors presets when the start date moves, but leaves custom rules alone", () => {
    expect(reanchorRule("FREQ=WEEKLY;BYDAY=FR", FRI, "2027-01-18")).toBe("FREQ=WEEKLY;BYDAY=MO");
    expect(reanchorRule("FREQ=MONTHLY;BYMONTHDAY=15", FRI, "2027-01-20")).toBe("FREQ=MONTHLY;BYMONTHDAY=20");
    expect(reanchorRule("FREQ=WEEKLY;BYDAY=MO,WE", FRI, "2027-01-18")).toBe("FREQ=WEEKLY;BYDAY=MO,WE");
    expect(reanchorRule(null, FRI, "2027-01-18")).toBeNull();
  });
});

describe("custom rules", () => {
  it("round-trips through the editor model", () => {
    const rules = [
      "FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE;COUNT=10",
      "FREQ=MONTHLY;BYDAY=3FR",
      "FREQ=DAILY;UNTIL=20270301",
      "FREQ=YEARLY",
    ];
    for (const r of rules) expect(buildRule(specFromRule(r, FRI, "UTC"), FRI)).toBe(r);
  });

  it("builds monthly-by-weekday from the start date, including 'last'", () => {
    expect(weekdayPosition(FRI)).toBe(3);
    expect(weekdayPosition("2027-01-29")).toBe(-1);
    const spec = { ...specFromRule("FREQ=MONTHLY", "2027-01-29", "UTC"), monthlyBy: "weekday" as const };
    expect(buildRule(spec, "2027-01-29")).toBe("FREQ=MONTHLY;BYDAY=-1FR");
  });

  it("reads a UTC UNTIL back as the local date", () => {
    // Backend stores 23:59:59 local on 5 Mar in New York as 04:59:59Z on 6 Mar.
    expect(untilToLocalDate("20270306T045959Z", "America/New_York")).toBe("2027-03-05");
    expect(specFromRule("FREQ=DAILY;UNTIL=20270306T045959Z", FRI, "America/New_York").until).toBe("2027-03-05");
  });

  it("keeps at least one weekday and clamps counts", () => {
    const spec = { ...specFromRule("FREQ=WEEKLY", FRI, "UTC"), byDay: [], end: "count" as const, count: 5000 };
    expect(buildRule(spec, FRI)).toBe("FREQ=WEEKLY;BYDAY=FR;COUNT=1000");
  });
});

describe("describeRule", () => {
  it.each([
    ["FREQ=DAILY", "Daily"],
    ["FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", "Every weekday"],
    ["FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE", "Every 2 weeks on Mon, Wed"],
    ["FREQ=MONTHLY;BYMONTHDAY=15;COUNT=3", "Monthly on day 15, 3 times"],
    ["FREQ=MONTHLY;BYDAY=-1FR", "Monthly on the last Friday"],
    ["FREQ=YEARLY", "Annually on Jan 15"],
    ["FREQ=DAILY;COUNT=1", "Daily, 1 time"],
    ["", "Does not repeat"],
  ])("%s -> %s", (rule, text) => {
    expect(describeRule(rule, { startDate: FRI })).toBe(text);
  });

  it("shows UNTIL in the event's zone", () => {
    expect(describeRule("FREQ=DAILY;UNTIL=20270306T045959Z", { tz: "America/New_York" })).toBe("Daily, until 5 Mar 2027");
  });
});

describe("occurrence identity", () => {
  it("formats keys like the API", () => {
    expect(occurrenceKey("2027-03-15T13:00:00Z")).toBe("20270315T130000Z");
    expect(occurrenceKey("2027-03-15T18:30:00+05:30")).toBe("20270315T130000Z");
  });

  it("tells occurrences from series and single events", () => {
    const virtual = { id: "s", recurring_event_id: "s", is_recurring: true, original_start_at: "2027-01-01T09:00:00Z" };
    const edited = { id: "o", recurring_event_id: "s", is_recurring: true, original_start_at: "2027-01-02T09:00:00Z" };
    const master = { id: "s", recurring_event_id: null, is_recurring: true, original_start_at: null };
    const single = { id: "x", recurring_event_id: null, is_recurring: false, original_start_at: null };
    expect([virtual, edited, master, single].map(isOccurrence)).toEqual([true, true, false, false]);
    expect([virtual, edited, master].map(seriesIdOf)).toEqual(["s", "s", "s"]);
  });
});

describe("shiftSeriesPayload", () => {
  it("applies an occurrence's move to the whole series", () => {
    const master = { start_at: "2027-01-04T09:00:00Z", end_at: "2027-01-04T10:00:00Z" } as CalendarEvent;
    const occ = { start_at: "2027-01-11T09:00:00Z", end_at: "2027-01-11T10:00:00Z" } as CalendarEvent;
    const data = { start_at: "2027-01-11T10:30:00Z", end_at: "2027-01-11T12:00:00Z" } as EventPayload;
    expect(shiftSeriesPayload(master, occ, data)).toMatchObject({
      start_at: "2027-01-04T10:30:00.000Z",
      end_at: "2027-01-04T12:00:00.000Z",
    });
  });
});
