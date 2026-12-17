import type { AccessRole, Calendar, CalendarEvent, ShareRole } from "@/types";

export const SHARE_ROLES: { value: ShareRole; label: string; description: string }[] = [
  { value: "free_busy", label: "See only free/busy", description: "Sees when you're busy, without any details" },
  { value: "view", label: "See all event details", description: "Sees titles, times, places and notes" },
  { value: "edit", label: "Make changes to events", description: "Can add, change and delete events" },
];

export const ROLE_LABEL: Record<AccessRole, string> = {
  owner: "Owner",
  edit: "Can edit",
  view: "View only",
  invited: "Invited",
  free_busy: "Free/busy only",
};

/** Can the current user change this event (or add events to this calendar)? */
export function canEdit(x: Pick<CalendarEvent, "access"> | Pick<Calendar, "access_role"> | null | undefined): boolean {
  if (!x) return false;
  const role = "access" in x ? x.access : x.access_role;
  return role === "owner" || role === "edit";
}

/** Calendars the user can add events to: their own, then ones shared with edit rights. */
export function writableCalendars(calendars: Calendar[]): Calendar[] {
  return calendars.filter((c) => canEdit(c));
}

export const ownCalendars = (calendars: Calendar[]) => calendars.filter((c) => c.access_role === "owner");
export const sharedCalendars = (calendars: Calendar[]) => calendars.filter((c) => c.access_role !== "owner");
