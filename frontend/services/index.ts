import { api, readNdjson } from "@/lib/api";
import type {
  Analytics,
  AssistantEvent,
  AppNotification,
  AttendeeStatus,
  Availability,
  Calendar,
  CalendarShare,
  CalendarEvent,
  CalendarType,
  Category,
  DashboardSummary,
  EventPayload,
  EventStatus,
  ImportResult,
  Page,
  Preferences,
  PreferencesUpdate,
  SearchResults,
  ServerMeta,
  Task,
  TaskPayload,
  TaskPriority,
  TaskStatus,
  ShareRole,
  TokenResponse,
  User,
} from "@/types";

export const authService = {
  login: (email: string, password: string, timezone?: string) =>
    api<TokenResponse>("/auth/login", { method: "POST", body: { email, password, timezone } }),
  register: (data: { email: string; password: string; full_name: string; timezone: string }) =>
    api<TokenResponse>("/auth/register", { method: "POST", body: data }),
  logout: () => api<void>("/auth/logout", { method: "POST" }),
};

export const userService = {
  me: () => api<User>("/users/me"),
  update: (data: { full_name: string }) => api<User>("/users/me", { method: "PATCH", body: data }),
  updatePreferences: (data: PreferencesUpdate) =>
    api<Preferences>("/users/me/preferences", { method: "PUT", body: data }),
  changePassword: (current_password: string, new_password: string) =>
    api<void>("/users/me/password", { method: "POST", body: { current_password, new_password } }),
};

export const calendarService = {
  list: () => api<Calendar[]>("/calendars"),
  create: (data: Pick<Calendar, "name" | "color" | "type">) =>
    api<Calendar>("/calendars", { method: "POST", body: data }),
  update: (id: string, data: Partial<Pick<Calendar, "name" | "color" | "type">>) =>
    api<Calendar>(`/calendars/${id}`, { method: "PATCH", body: data }),
  remove: (id: string) => api<void>(`/calendars/${id}`, { method: "DELETE" }),
  /** iCalendar file of one calendar, or of all calendars when id is omitted. */
  exportIcs: (id?: string) =>
    api<Blob>(id ? `/calendars/${id}/export.ics` : "/calendars/export.ics", { responseType: "blob" }),
  importIcs: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api<ImportResult>(`/calendars/${id}/import`, { method: "POST", body: form });
  },
  shares: (id: string) => api<CalendarShare[]>(`/calendars/${id}/shares`),
  share: (id: string, email: string, role: ShareRole) =>
    api<CalendarShare>(`/calendars/${id}/shares`, { method: "POST", body: { email, role } }),
  updateShare: (id: string, shareId: string, role: ShareRole) =>
    api<CalendarShare>(`/calendars/${id}/shares/${shareId}`, { method: "PATCH", body: { role } }),
  removeShare: (id: string, shareId: string) => api<void>(`/calendars/${id}/shares/${shareId}`, { method: "DELETE" }),
  /** Remove a calendar someone shared with you from your list. */
  leave: (id: string) => api<void>(`/calendars/${id}/membership`, { method: "DELETE" }),
};

export const categoryService = {
  list: () => api<Category[]>("/categories"),
  create: (data: Pick<Category, "name" | "color">) => api<Category>("/categories", { method: "POST", body: data }),
  update: (id: string, data: Partial<Pick<Category, "name" | "color">>) =>
    api<Category>(`/categories/${id}`, { method: "PATCH", body: data }),
  remove: (id: string) => api<void>(`/categories/${id}`, { method: "DELETE" }),
};

export interface EventQuery {
  start: string;
  end: string;
  type?: CalendarType;
  calendar_id?: string[];
  category_id?: string[];
  status?: EventStatus[];
}

export type OccurrenceScopeParam = "this" | "following";

export const eventService = {
  list: (q: EventQuery, signal?: AbortSignal) => api<CalendarEvent[]>("/events", { query: { ...q }, signal }),
  get: (id: string) => api<CalendarEvent>(`/events/${id}`),
  create: (data: EventPayload) => api<CalendarEvent>("/events", { method: "POST", body: data }),
  update: (id: string, data: EventPayload) => api<CalendarEvent>(`/events/${id}`, { method: "PUT", body: data }),
  remove: (id: string) => api<void>(`/events/${id}`, { method: "DELETE" }),
  updateOccurrence: (seriesId: string, key: string, data: EventPayload, scope: OccurrenceScopeParam) =>
    api<CalendarEvent>(`/events/${seriesId}/occurrences/${key}`, { method: "PUT", body: data, query: { scope } }),
  removeOccurrence: (seriesId: string, key: string, scope: OccurrenceScopeParam) =>
    api<void>(`/events/${seriesId}/occurrences/${key}`, { method: "DELETE", query: { scope } }),
  /** One date of a series, with its own edits and meeting. */
  getOccurrence: (seriesId: string, key: string) => api<CalendarEvent>(`/events/${seriesId}/occurrences/${key}`),
  respond: (id: string, status: Exclude<AttendeeStatus, "needs_action">) =>
    api<CalendarEvent>(`/events/${id}/response`, { method: "PUT", body: { status } }),
  /** A working Meet Mind meeting: created if missing, replaced if it has already been held. */
  addMeeting: (id: string, occurrence?: string) =>
    api<CalendarEvent>(`/events/${id}/meeting`, { method: "POST", query: { occurrence } }),
  /** Timed events overlapping [start, end); `exclude` = ids of the event being edited. */
  conflicts: (start: string, end: string, exclude: string[] = [], signal?: AbortSignal) =>
    api<CalendarEvent[]>("/events/conflicts", { query: { start, end, exclude }, signal }),
};

export interface TaskQuery {
  status?: TaskStatus[];
  priority?: TaskPriority;
  limit?: number;
  offset?: number;
}

export const taskService = {
  list: (q: TaskQuery = {}) => api<Page<Task>>("/tasks", { query: { ...q } }),
  create: (data: TaskPayload) => api<Task>("/tasks", { method: "POST", body: data }),
  update: (id: string, data: TaskPayload) => api<Task>(`/tasks/${id}`, { method: "PUT", body: data }),
  patch: (id: string, data: Partial<TaskPayload>) => api<Task>(`/tasks/${id}`, { method: "PATCH", body: data }),
  remove: (id: string) => api<void>(`/tasks/${id}`, { method: "DELETE" }),
};

export const notificationService = {
  list: (q: { unread?: boolean; limit?: number; offset?: number } = {}) =>
    api<Page<AppNotification>>("/notifications", { query: { ...q } }),
  unreadCount: () => api<{ count: number }>("/notifications/unread-count"),
  markRead: (id: string) => api<AppNotification>(`/notifications/${id}/read`, { method: "POST" }),
  markAllRead: () => api<{ updated: number }>("/notifications/read-all", { method: "POST" }),
};

export interface SearchQuery {
  q?: string;
  start?: string;
  end?: string;
  calendar_id?: string[];
  category_id?: string[];
  event_status?: EventStatus[];
  task_status?: TaskStatus[];
  priority?: TaskPriority[];
  attendee?: string;
  types?: ("events" | "tasks")[];
  limit?: number;
  offset?: number;
}

export const dashboardService = {
  summary: () => api<DashboardSummary>("/dashboard/summary"),
  search: (q: string, signal?: AbortSignal) => api<SearchResults>("/search", { query: { q, limit: 8 }, signal }),
  advancedSearch: (q: SearchQuery, signal?: AbortSignal) =>
    api<SearchResults>("/search", { query: { ...q }, signal }),
  meta: () => api<ServerMeta>("/meta"),
};

export interface AvailabilityQuery {
  start: string;
  end: string;
  duration_minutes: number;
  with?: string[];
  working_hours_only?: boolean;
  limit?: number;
}

export const planningService = {
  availability: (q: AvailabilityQuery, signal?: AbortSignal) =>
    api<Availability>("/availability", { query: { ...q }, signal }),
  analytics: (start: string, end: string, signal?: AbortSignal) =>
    api<Analytics>("/analytics", { query: { start, end }, signal }),
};

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export const assistantService = {
  /** One assistant turn, as a stream of progress events. */
  async *chat(messages: ChatMessage[], signal?: AbortSignal): AsyncGenerator<AssistantEvent> {
    const res = await api<Response>("/assistant/chat", {
      method: "POST",
      body: { messages },
      responseType: "response",
      signal,
    });
    yield* readNdjson<AssistantEvent>(res);
  },
};
