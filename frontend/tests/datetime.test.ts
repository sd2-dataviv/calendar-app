import { describe, expect, it } from "vitest";

import {
  allDayRange,
  allTimeZones,
  normalizeTimeZone,
  allDayToUtc,
  formatEventWhen,
  localToUtcIso,
  rangeStrToUtc,
  utcToLocalParts,
} from "@/lib/datetime";
import type { CalendarEvent } from "@/types";

describe("time zone conversion", () => {
  it("converts local wall time to UTC", () => {
    expect(localToUtcIso("2027-01-15", "09:30", "Asia/Kolkata")).toBe("2027-01-15T04:00:00Z");
    expect(localToUtcIso("2027-01-15", "09:30", "UTC")).toBe("2027-01-15T09:30:00Z");
  });

  it("handles daylight saving time", () => {
    // New York is UTC-5 in winter, UTC-4 in summer.
    expect(localToUtcIso("2027-01-15", "09:00", "America/New_York")).toBe("2027-01-15T14:00:00Z");
    expect(localToUtcIso("2027-07-15", "09:00", "America/New_York")).toBe("2027-07-15T13:00:00Z");
  });

  it("round-trips UTC to local parts", () => {
    expect(utcToLocalParts("2027-01-15T20:00:00Z", "Asia/Kolkata")).toEqual({ date: "2027-01-16", time: "01:30" });
    const iso = localToUtcIso("2027-03-10", "23:45", "Australia/Sydney");
    expect(utcToLocalParts(iso, "Australia/Sydney")).toEqual({ date: "2027-03-10", time: "23:45" });
  });

  it("parses FullCalendar range strings", () => {
    expect(rangeStrToUtc("2027-05-01T00:00:00+05:30", "Asia/Kolkata")).toBe("2027-04-30T18:30:00Z");
    expect(rangeStrToUtc("2027-05-01", "Asia/Kolkata")).toBe("2027-04-30T18:30:00Z");
  });

  it("treats all-day events as floating dates with an exclusive end", () => {
    expect(allDayToUtc("2027-05-01")).toBe("2027-05-01T00:00:00Z");
    expect(allDayRange({ start_at: "2027-05-01T00:00:00Z", end_at: "2027-05-04T00:00:00Z" })).toEqual({
      startDate: "2027-05-01",
      endDate: "2027-05-03",
    });
  });

  it("formats event times in the requested zone and format", () => {
    const ev = {
      all_day: false,
      start_at: "2027-01-15T04:00:00Z",
      end_at: "2027-01-15T05:00:00Z",
    } as CalendarEvent;
    expect(formatEventWhen(ev, "Asia/Kolkata", "24h")).toBe("Fri 15 Jan · 09:30 – 10:30");
    expect(formatEventWhen(ev, "UTC", "12h")).toBe("Fri 15 Jan · 4:00 AM – 5:00 AM");
  });
});

describe("time zone list", () => {
  it("uses current IANA names instead of legacy aliases", () => {
    expect(normalizeTimeZone("Asia/Calcutta")).toBe("Asia/Kolkata");
    expect(normalizeTimeZone("Europe/Paris")).toBe("Europe/Paris");
    const zones = allTimeZones();
    expect(zones[0]).toBe("UTC");
    expect(zones).not.toContain("Asia/Calcutta");
    expect(zones).toContain("Asia/Kolkata");
    expect(new Set(zones).size).toBe(zones.length);
  });
});
