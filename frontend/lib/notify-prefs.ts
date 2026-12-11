import { DateTime } from "luxon";

import type { NotificationType, Preferences } from "@/types";

/** Minutes after midnight -> "HH:MM". */
export function minutesToTime(m: number): string {
  const h = Math.floor(m / 60) % 24;
  return `${String(h).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
}

/** "HH:MM" -> minutes after midnight (null if malformed). */
export function timeToMinutes(t: string): number | null {
  const m = /^(\d{1,2}):(\d{2})$/.exec(t);
  if (!m) return null;
  const h = Number(m[1]);
  const min = Number(m[2]);
  return h < 24 && min < 60 ? h * 60 + min : null;
}

/** Is `now` inside the user's quiet hours (in their time zone)? */
export function inQuietHours(
  prefs: Pick<Preferences, "quiet_hours_enabled" | "quiet_start_minutes" | "quiet_end_minutes" | "timezone">,
  now: Date = new Date(),
): boolean {
  if (!prefs.quiet_hours_enabled) return false;
  const { quiet_start_minutes: start, quiet_end_minutes: end } = prefs;
  if (start === end) return false;
  const local = DateTime.fromJSDate(now).setZone(prefs.timezone);
  const m = local.hour * 60 + local.minute;
  return start < end ? m >= start && m < end : m >= start || m < end;
}

/** Should a new notification of this type pop up as a desktop (browser) notification? */
export function wantsBrowserPopup(
  prefs: Pick<
    Preferences,
    "notification_channels" | "quiet_hours_enabled" | "quiet_start_minutes" | "quiet_end_minutes" | "timezone"
  >,
  type: NotificationType,
  now: Date = new Date(),
): boolean {
  const channel = prefs.notification_channels?.[type];
  if (channel && channel.browser === false) return false;
  return !inQuietHours(prefs, now);
}
