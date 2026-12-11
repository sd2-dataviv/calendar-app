import { render, screen } from "@testing-library/react";
import { DateTime } from "luxon";
import { describe, expect, it } from "vitest";

import { formatHours, niceMax } from "@/components/analytics/charts";
import { DEFAULT_PREFS } from "@/hooks/use-auth";
import { canEdit, writableCalendars } from "@/lib/access";
import { readNdjson } from "@/lib/api";
import { MarkdownLite } from "@/lib/markdown-lite";
import { inQuietHours, minutesToTime, timeToMinutes, wantsBrowserPopup } from "@/lib/notify-prefs";
import { periodRange } from "@/lib/periods";
import type { Calendar } from "@/types";

const cal = (access_role: Calendar["access_role"]): Calendar => ({
  id: access_role,
  name: access_role,
  color: "#000000",
  type: "personal",
  is_default: false,
  access_role,
  owner: null,
  share_count: 0,
});

describe("access", () => {
  it("only owners and editors can change things", () => {
    expect(canEdit({ access: "owner" })).toBe(true);
    expect(canEdit({ access: "edit" })).toBe(true);
    expect(canEdit({ access: "view" })).toBe(false);
    expect(canEdit({ access_role: "free_busy" })).toBe(false);
    expect(writableCalendars([cal("owner"), cal("view"), cal("edit"), cal("free_busy")]).map((c) => c.id)).toEqual([
      "owner",
      "edit",
    ]);
  });
});

describe("notification preferences", () => {
  const at = (iso: string) => DateTime.fromISO(iso, { zone: "UTC" }).toJSDate();

  it("converts between minutes and HH:MM", () => {
    expect(minutesToTime(0)).toBe("00:00");
    expect(minutesToTime(1320)).toBe("22:00");
    expect(timeToMinutes("07:30")).toBe(450);
    expect(timeToMinutes("25:00")).toBeNull();
    expect(timeToMinutes("garbage")).toBeNull();
  });

  it("detects quiet hours, including overnight ranges in the user's zone", () => {
    const prefs = { ...DEFAULT_PREFS, quiet_hours_enabled: true, quiet_start_minutes: 1320, quiet_end_minutes: 420 };
    expect(inQuietHours(prefs, at("2026-12-14T23:00"))).toBe(true);
    expect(inQuietHours(prefs, at("2026-12-14T06:59"))).toBe(true);
    expect(inQuietHours(prefs, at("2026-12-14T07:00"))).toBe(false);
    expect(inQuietHours({ ...prefs, quiet_hours_enabled: false }, at("2026-12-14T23:00"))).toBe(false);
    // 22:00 in Kolkata is 16:30 UTC.
    expect(inQuietHours({ ...prefs, timezone: "Asia/Kolkata" }, at("2026-12-14T16:30"))).toBe(true);
    expect(inQuietHours({ ...prefs, timezone: "Asia/Kolkata" }, at("2026-12-14T16:29"))).toBe(false);
  });

  it("respects the per-type browser switch", () => {
    const prefs = { ...DEFAULT_PREFS, notification_channels: { task_due: { email: true, browser: false } } };
    expect(wantsBrowserPopup(prefs, "task_due")).toBe(false);
    expect(wantsBrowserPopup(prefs, "event_reminder")).toBe(true);
  });
});

describe("analytics helpers", () => {
  it("picks readable axis maxima and hour labels", () => {
    expect(niceMax(0)).toBe(1);
    expect(niceMax(3.2)).toBe(5);
    expect(niceMax(7)).toBe(10);
    expect(niceMax(12)).toBe(20);
    expect(formatHours(0.5)).toBe("30 min");
    expect(formatHours(2)).toBe("2 h");
    expect(formatHours(1.25)).toBe("1.3 h");
  });

  it("computes periods in the user's zone and week start", () => {
    const now = DateTime.fromISO("2026-12-11T10:00", { zone: "UTC" }); // a Friday
    expect(periodRange("this_week", "UTC", 1, now)).toEqual({
      start: "2026-12-07T00:00:00.000Z",
      end: "2026-12-14T00:00:00.000Z",
    });
    expect(periodRange("this_week", "UTC", 0, now).start).toBe("2026-12-06T00:00:00.000Z");
    expect(periodRange("last_30", "Asia/Kolkata", 1, now)).toEqual({
      start: "2026-11-11T18:30:00.000Z",
      end: "2026-12-11T18:30:00.000Z",
    });
  });
});

describe("assistant streaming", () => {
  it("parses NDJSON split across chunks", async () => {
    const enc = new TextEncoder();
    const parts = ['{"type":"st', 'ep"}\n{"type":"delta","content":"Hi"}\n', '{"type":"message","content":"Hi"}'];
    const body = new ReadableStream({
      start(c) {
        parts.forEach((p) => c.enqueue(enc.encode(p)));
        c.close();
      },
    });
    const out = [];
    for await (const ev of readNdjson(new Response(body))) out.push(ev);
    expect(out).toEqual([
      { type: "step" },
      { type: "delta", content: "Hi" },
      { type: "message", content: "Hi" },
    ]);
  });

  it("renders replies as safe light markdown", () => {
    const { container } = render(
      <MarkdownLite text={"You're free at **2 PM**.\n\n- Mon: <b>x</b>\n- Tue\n\n1. one\n2. two"} />,
    );
    expect(screen.getByText("2 PM").tagName).toBe("STRONG");
    expect(container.querySelectorAll("ul li")).toHaveLength(2);
    expect(container.querySelectorAll("ol li")).toHaveLength(2);
    expect(container.querySelector("b")).toBeNull(); // raw HTML stays text
    expect(screen.getByText("Mon: <b>x</b>")).toBeTruthy();
  });
});
