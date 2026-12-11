/**
 * Save / delete an event, honouring the recurrence scope the user picked
 * ("this event", "this and following", "all events").
 */
import { isOccurrence, occurrenceKey, seriesIdOf } from "@/lib/recurrence";
import { eventService } from "@/services";
import type { CalendarEvent, EventPayload, RecurrenceScope } from "@/types";

/**
 * "All events" edited from one occurrence: apply the same shift and duration to the series.
 * E.g. moving Tuesday's 9:00 occurrence to 10:00 moves the whole series one hour.
 */
export function shiftSeriesPayload(master: CalendarEvent, occurrence: CalendarEvent, data: EventPayload): EventPayload {
  const delta = Date.parse(data.start_at) - Date.parse(occurrence.start_at);
  const duration = Date.parse(data.end_at) - Date.parse(data.start_at);
  const start = Date.parse(master.start_at) + delta;
  return {
    ...data,
    start_at: new Date(start).toISOString(),
    end_at: new Date(start + duration).toISOString(),
  };
}

export async function saveEvent(
  target: CalendarEvent | null | undefined,
  data: EventPayload,
  scope: RecurrenceScope = "all",
): Promise<CalendarEvent> {
  if (!target) return eventService.create(data);
  if (!isOccurrence(target)) return eventService.update(target.id, data);

  const seriesId = seriesIdOf(target);
  const key = occurrenceKey(target.original_start_at!);
  if (scope === "this") return eventService.updateOccurrence(seriesId, key, { ...data, rrule: null }, "this");
  if (scope === "following") return eventService.updateOccurrence(seriesId, key, data, "following");
  const master = await eventService.get(seriesId);
  return eventService.update(seriesId, shiftSeriesPayload(master, target, data));
}

export async function deleteEvent(target: CalendarEvent, scope: RecurrenceScope = "all"): Promise<void> {
  if (!isOccurrence(target)) return eventService.remove(target.id);
  const seriesId = seriesIdOf(target);
  if (scope === "all") return eventService.remove(seriesId);
  return eventService.removeOccurrence(seriesId, occurrenceKey(target.original_start_at!), scope);
}

/** The editable payload of an existing event, e.g. to re-save it with new times after a drag. */
export function eventToPayload(e: CalendarEvent): EventPayload {
  return {
    title: e.title,
    description: e.description,
    location: e.location,
    start_at: e.start_at,
    end_at: e.end_at,
    all_day: e.all_day,
    timezone: e.timezone,
    status: e.status,
    calendar_id: e.calendar_id,
    category_id: e.category_id,
    reminders: e.reminders.map((r) => r.minutes_before),
    attendees: e.attendees.map((a) => ({ email: a.email, name: a.name, response_status: a.response_status })),
    rrule: e.rrule,
  };
}

/** Ids that identify `e` for conflict checks (so an event never conflicts with itself). */
export function selfIds(e: CalendarEvent | null | undefined): string[] {
  if (!e) return [];
  return [...new Set([e.occurrence_id, e.id].filter(Boolean))];
}
