"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { errorMessage } from "@/lib/api";
import {
  calendarService,
  categoryService,
  dashboardService,
  eventService,
  notificationService,
  taskService,
  type EventQuery,
  type TaskQuery,
} from "@/services";
import type { EventPayload, TaskPayload } from "@/types";

export const keys = {
  calendars: ["calendars"] as const,
  categories: ["categories"] as const,
  events: (q?: EventQuery) => (q ? (["events", q] as const) : (["events"] as const)),
  event: (id: string) => ["event", id] as const,
  tasks: (q?: TaskQuery) => (q ? (["tasks", q] as const) : (["tasks"] as const)),
  dashboard: ["dashboard"] as const,
  notifications: ["notifications"] as const,
  search: (q: string) => ["search", q] as const,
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

/** Invalidate everything derived from events/tasks. */
function useInvalidateSchedule() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["events"] });
    qc.invalidateQueries({ queryKey: ["event"] });
    qc.invalidateQueries({ queryKey: ["tasks"] });
    qc.invalidateQueries({ queryKey: keys.dashboard });
    qc.invalidateQueries({ queryKey: ["search"] });
  };
}

export function useSaveEvent() {
  const invalidate = useInvalidateSchedule();
  return useMutation({
    mutationFn: ({ id, data }: { id?: string; data: EventPayload }) =>
      id ? eventService.update(id, data) : eventService.create(data),
    onSuccess: (_, vars) => {
      invalidate();
      toast.success(vars.id ? "Event updated" : "Event created");
    },
  });
}

export function useDeleteEvent() {
  const invalidate = useInvalidateSchedule();
  return useMutation({
    mutationFn: (id: string) => eventService.remove(id),
    onSuccess: () => {
      invalidate();
      toast.success("Event deleted");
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
