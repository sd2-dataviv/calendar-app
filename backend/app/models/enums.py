import enum


class CalendarType(str, enum.Enum):
    personal = "personal"
    professional = "professional"


class EventStatus(str, enum.Enum):
    confirmed = "confirmed"
    tentative = "tentative"
    cancelled = "cancelled"


class AttendeeStatus(str, enum.Enum):
    needs_action = "needs_action"
    accepted = "accepted"
    declined = "declined"
    tentative = "tentative"


class TaskPriority(str, enum.Enum):
    low = "low"
    medium = "medium"
    high = "high"


class TaskStatus(str, enum.Enum):
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"


class NotificationType(str, enum.Enum):
    event_reminder = "event_reminder"
    task_due = "task_due"
    system = "system"
    calendar_shared = "calendar_shared"
    daily_agenda = "daily_agenda"
    weekly_report = "weekly_report"
    event_invitation = "event_invitation"


class ShareRole(str, enum.Enum):
    """What a person a calendar is shared with may do, weakest first."""

    free_busy = "free_busy"  # sees when the owner is busy, no details
    view = "view"  # sees event details
    edit = "edit"  # creates, changes and deletes events


class CalendarViewName(str, enum.Enum):
    day = "day"
    week = "week"
    month = "month"
    year = "year"


class TimeFormat(str, enum.Enum):
    h12 = "12h"
    h24 = "24h"


class Theme(str, enum.Enum):
    light = "light"
    dark = "dark"
    system = "system"
