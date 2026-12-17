"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { errorMessage } from "@/lib/api";
import { deleteEvent, saveEvent } from "@/lib/event-actions";
import { isOccurrence, occurrenceKey } from "@/lib/recurrence";
import {
  calendarService,
  categoryService,
  dashboardService,
  eventService,
  notificationService,
  planningService,
  taskService,
  type AvailabilityQuery,
  type EventQuery,
  type SearchQuery,
  type TaskQuery,
} from "@/services";
import type { AttendeeStatus, CalendarEvent, EventPayload, RecurrenceScope, TaskPayload } from "@/types";

export const keys = {
  calendars: ["calendars"] as const,
  categories: ["categories"] as const,
  events: (q?: EventQuery) => (q ? (["events", q] as const) : (["events"] as const)),
  event: (id: string) => ["event", id] as const,
  tasks: (q?: TaskQuery) => (q ? (["tasks", q] as const) : (["tasks"] as const)),
  dashboard: ["dashboard"] as const,
  notifications: ["notifications"] as const,
  search: (q: string) => ["search", q] as const,
  advancedSearch: (q: SearchQuery) => ["search", "advanced", q] as const,
  meta: ["meta"] as const,
  shares: (calendarId: string) => ["shares", calendarId] as const,
  availability: (q: AvailabilityQuery) => ["availability", q] as const,
  analytics: (start: string, end: string) => ["analytics", start, end] as const,
};

export const useCalendars = () => useQuery({ queryKey: keys.calendars, queryFn: calendarService.list });
export const useCategories = () => useQuery({ queryKey: keys.categories, queryFn: categoryService.list });

export function useEvents(q: EventQuery | null) {
  return useQuery({
    queryKey: keys.events(q ?? undefined),
    queryFn: ({ signal }) => eventService.list(q!, signal),
    enabled: !!q,
    placeholderData: keepPreviousData,
  });
}

export const useEvent = (id: string | null) =>
  useQuery({ queryKey: keys.event(id ?? ""), queryFn: () => eventService.get(id!), enabled: !!id });

export const useTasks = (q: TaskQuery) =>
  useQuery({ queryKey: keys.tasks(q), queryFn: () => taskService.list(q), placeholderData: keepPreviousData });

export const useDashboard = () => useQuery({ queryKey: keys.dashboard, queryFn: dashboardService.summary });

export const useMeta = () => useQuery({ queryKey: keys.meta, queryFn: dashboardService.meta, staleTime: Infinity });

export function useAdvancedSearch(q: SearchQuery | null) {
  return useQuery({
    queryKey: keys.advancedSearch(q ?? {}),
    queryFn: ({ signal }) => dashboardService.advancedSearch(q!, signal),
    enabled: !!q,
    placeholderData: keepPreviousData,
  });
}

export const useShares = (calendarId: string | null) =>
  useQuery({
    queryKey: keys.shares(calendarId ?? ""),
    queryFn: () => calendarService.shares(calendarId!),
    enabled: !!calendarId,
  });

export const useAvailability = (q: AvailabilityQuery | null) =>
  useQuery({
    queryKey: keys.availability(q ?? { start: "", end: "", duration_minutes: 0 }),
    queryFn: ({ signal }) => planningService.availability(q!, signal),
    enabled: !!q,
    staleTime: 30_000,
  });

export const useAnalytics = (range: { start: string; end: string } | null) =>
  useQuery({
    queryKey: keys.analytics(range?.start ?? "", range?.end ?? ""),
    queryFn: ({ signal }) => planningService.analytics(range!.start, range!.end, signal),
    enabled: !!range,
    placeholderData: keepPreviousData,
  });

/** Invalidate everything derived from events/tasks. */
function useInvalidateSchedule() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["events"] });
    qc.invalidateQueries({ queryKey: ["event"] });
    qc.invalidateQueries({ queryKey: ["tasks"] });
    qc.invalidateQueries({ queryKey: keys.dashboard });
    qc.invalidateQueries({ queryKey: ["search"] });
    qc.invalidateQueries({ queryKey: ["availability"] });
    qc.invalidateQueries({ queryKey: ["analytics"] });
  };
}

export interface SaveEventVars {
  /** The event (or occurrence) being edited; omit to create. */
  target?: CalendarEvent | null;
  data: EventPayload;
  scope?: RecurrenceScope;
  /** Toast text; false for none. */
  message?: string | false;
}

const SCOPE_TEXT: Record<RecurrenceScope, string> = {
  this: "",
  following: " (this and following events)",
  all: " (all events)",
};

export function useSaveEvent() {
  const invalidate = useInvalidateSchedule();
  return useMutation({
    mutationFn: ({ target, data, scope }: SaveEventVars) => saveEvent(target, data, scope),
    onSettled: invalidate,
    onSuccess: (saved, vars) => {
      if (saved.meeting_error) {
        toast.warning("Saved, but without a meeting link", {
          description: `${saved.meeting_error} You can create the link from the event later.`,
          duration: 10_000,
        });
      }
      if (vars.message === false) return;
      const scoped = vars.target?.is_recurring && vars.scope ? SCOPE_TEXT[vars.scope] : "";
      toast.success(vars.message ?? (vars.target ? `Event updated${scoped}` : "Event created"));
    },
  });
}

export function useRespond() {
  const invalidate = useInvalidateSchedule();
  return useMutation({
    mutationFn: ({ event, status }: { event: CalendarEvent; status: Exclude<AttendeeStatus, "needs_action"> }) =>
      eventService.respond(event.id, status),
    onSuccess: invalidate,
    onError: (e) => toast.error(errorMessage(e)),
  });
}

export function useAddMeeting() {
  const invalidate = useInvalidateSchedule();
  return useMutation({
    mutationFn: (event: CalendarEvent) =>
      // An individually edited date is its own row; any other date is found through its series.
      isOccurrence(event) && event.id === event.recurring_event_id
        ? eventService.addMeeting(event.id, occurrenceKey(event.original_start_at!))
        : eventService.addMeeting(event.id),
    onSuccess: invalidate,
    onError: (e) => toast.error(errorMessage(e)),
  });
}

export function useDeleteEvent() {
  const invalidate = useInvalidateSchedule();
  return useMutation({
    mutationFn: ({ event, scope }: { event: CalendarEvent; scope?: RecurrenceScope }) => deleteEvent(event, scope),
    onSuccess: (_, vars) => {
      invalidate();
      toast.success(`Event deleted${vars.event.is_recurring && vars.scope ? SCOPE_TEXT[vars.scope] : ""}`);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
}

export function useSaveTask() {
  const invalidate = useInvalidateSchedule();
  return useMutation({
    mutationFn: ({ id, data }: { id?: string; data: TaskPayload }) =>
      id ? taskService.update(id, data) : taskService.create(data),
    onSuccess: (_, vars) => {
      invalidate();
      toast.success(vars.id ? "Task updated" : "Task created");
    },
  });
}

export function usePatchTask() {
  const invalidate = useInvalidateSchedule();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<TaskPayload> }) => taskService.patch(id, data),
    onSuccess: invalidate,
    onError: (e) => toast.error(errorMessage(e)),
  });
}

export function useDeleteTask() {
  const invalidate = useInvalidateSchedule();
  return useMutation({
    mutationFn: (id: string) => taskService.remove(id),
    onSuccess: () => {
      invalidate();
      toast.success("Task deleted");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
}

export function useMarkNotificationRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => notificationService.markRead(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.notifications });
      qc.invalidateQueries({ queryKey: keys.dashboard });
    },
  });
}

export function useMarkAllNotificationsRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => notificationService.markAllRead(),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.notifications });
      qc.invalidateQueries({ queryKey: keys.dashboard });
    },
  });
}
