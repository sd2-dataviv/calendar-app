import type { CalendarEvent } from "@/types";

/** Text to paste into a chat or e-mail. */
export function invitationText(
  event: Pick<CalendarEvent, "title" | "meeting" | "location">,
  when: string,
  timezone: string,
): string {
  return [
    event.title,
    `${when} (${timezone.replace(/_/g, " ")})`,
    event.location && `Where: ${event.location}`,
    event.meeting && `\nJoin with Meet Mind: ${event.meeting.join_url}`,
    event.meeting && `Meeting code: ${event.meeting.join_code}`,
    event.meeting && "Sign in with your Instaviv account to join.",
  ]
    .filter(Boolean)
    .join("\n");
}

/** Meet Mind ends meetings after a set time; is the event planned for longer? */
export function isLongerThanMeeting(event: Pick<CalendarEvent, "start_at" | "end_at" | "all_day" | "meeting">): boolean {
  const limit = event.meeting?.time_limit_minutes;
  return !!limit && !event.all_day && Date.parse(event.end_at) - Date.parse(event.start_at) > limit * 60_000;
}
