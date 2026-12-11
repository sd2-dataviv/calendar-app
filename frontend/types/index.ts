export type UUID = string;

export type CalendarType = "personal" | "professional";
export type EventStatus = "confirmed" | "tentative" | "cancelled";
export type AttendeeStatus = "needs_action" | "accepted" | "declined" | "tentative";
export type TaskPriority = "low" | "medium" | "high";
export type TaskStatus = "pending" | "in_progress" | "completed";
export type NotificationType = "event_reminder" | "task_due" | "system";
export type CalendarViewName = "day" | "week" | "month" | "year";
export type TimeFormat = "12h" | "24h";
export type ThemePref = "light" | "dark" | "system";

export interface Preferences {
  timezone: string;
  week_start: number;
  default_view: CalendarViewName;
  time_format: TimeFormat;
  default_reminder_minutes: number | null;
  theme: ThemePref;
}

export interface User {
  id: UUID;
  email: string;
  full_name: string;
  created_at: string;
  preferences: Preferences;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: User;
}

export interface Calendar {
  id: UUID;
  name: string;
  color: string;
  type: CalendarType;
  is_default: boolean;
}

export interface Category {
  id: UUID;
  name: string;
  color: string;
}

export interface Attendee {
  id?: UUID;
  email: string;
  name: string | null;
  response_status: AttendeeStatus;
}

export interface Reminder {
  id: UUID;
  minutes_before: number;
  remind_at: string;
  sent_at: string | null;
}

export interface CalendarEvent {
  id: UUID;
  title: string;
  description: string | null;
  location: string | null;
  start_at: string;
  end_at: string;
  all_day: boolean;
  timezone: string;
  status: EventStatus;
  calendar_id: UUID;
  category_id: UUID | null;
  calendar: Calendar;
  category: Category | null;
  attendees: Attendee[];
  reminders: Reminder[];
  created_at: string;
  updated_at: string;
}

export interface EventPayload {
  title: string;
  description?: string | null;
  location?: string | null;
  start_at: string;
  end_at: string;
  all_day: boolean;
  timezone: string;
  status: EventStatus;
  calendar_id?: UUID | null;
  category_id?: UUID | null;
  reminders?: number[] | null;
  attendees?: { email: string; name?: string | null; response_status?: AttendeeStatus }[];
}

export interface Task {
  id: UUID;
  title: string;
  description: string | null;
  due_at: string | null;
  priority: TaskPriority;
  status: TaskStatus;
  calendar_id: UUID | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface TaskPayload {
  title: string;
  description?: string | null;
  due_at?: string | null;
  priority: TaskPriority;
  status: TaskStatus;
  calendar_id?: UUID | null;
}

export interface AppNotification {
  id: UUID;
  type: NotificationType;
  title: string;
  body: string | null;
  event_id: UUID | null;
  task_id: UUID | null;
  read_at: string | null;
  created_at: string;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface DashboardSummary {
  timezone: string;
  today_events: CalendarEvent[];
  upcoming_events: CalendarEvent[];
  overdue_tasks: Task[];
  due_today_tasks: Task[];
  open_task_count: number;
  unread_notifications: number;
}

export interface SearchResults {
  query: string;
  events: CalendarEvent[];
  tasks: Task[];
}
