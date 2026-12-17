import uuid
from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.models.enums import AttendeeStatus, EventStatus
from app.schemas.calendar import AccessRole, CalendarOut, CalendarOwner, CategoryOut
from app.schemas.common import AwareDatetime, NonBlankStr, ORMModel, TimeZoneName

MAX_REMINDER_MINUTES = 40320  # 4 weeks


class AttendeeIn(BaseModel):
    email: EmailStr
    name: str | None = Field(default=None, max_length=120)
    # Ignored for people who were invited: only they can answer.
    response_status: AttendeeStatus | None = None


class AttendeeOut(ORMModel):
    id: uuid.UUID
    email: str
    name: str | None
    response_status: AttendeeStatus
    invited: bool = False
    # How they were told. Null with `invited` true: the app couldn't reach them, so send them the link.
    invited_via: Literal["app", "email"] | None = None


class EventBase(BaseModel):
    title: NonBlankStr = Field(max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    location: str | None = Field(default=None, max_length=255)
    start_at: AwareDatetime
    end_at: AwareDatetime
    all_day: bool = False
    timezone: TimeZoneName = "UTC"
    status: EventStatus = EventStatus.confirmed
    calendar_id: uuid.UUID | None = None  # defaults to the user's default calendar
    category_id: uuid.UUID | None = None
    reminders: list[int] | None = Field(
        default=None,
        description="Minutes before start. Omit to use the user's default reminder.",
        max_length=5,
    )
    attendees: list[AttendeeIn] = Field(default_factory=list, max_length=100)
    rrule: str | None = Field(
        default=None,
        max_length=500,
        description="RFC 5545 recurrence rule, e.g. FREQ=WEEKLY;BYDAY=MO,WE;COUNT=10. Null = single event.",
    )

    video_meeting: bool | None = Field(
        default=None,
        description="Give the event a Meet Mind video meeting (or remove it). Omit to leave it as it is.",
    )

    @field_validator("rrule")
    @classmethod
    def _blank_rrule(cls, v: str | None):
        return v.strip() or None if v is not None else None

    @field_validator("reminders")
    @classmethod
    def _check_reminders(cls, v: list[int] | None):
        if v is None:
            return v
        for m in v:
            if m < 0 or m > MAX_REMINDER_MINUTES:
                raise ValueError(f"Reminder minutes must be between 0 and {MAX_REMINDER_MINUTES}")
        return sorted(set(v))

    @field_validator("attendees")
    @classmethod
    def _unique_attendees(cls, v: list[AttendeeIn]):
        seen: set[str] = set()
        out = []
        for a in v:
            key = a.email.lower()
            if key not in seen:
                seen.add(key)
                out.append(a)
        return out

    @model_validator(mode="after")
    def _check_range(self):
        if self.end_at < self.start_at:
            raise ValueError("end_at must be on or after start_at")
        return self


class EventCreate(EventBase):
    pass


class EventUpdate(EventBase):
    """Full replacement (PUT)."""


class OccurrenceScope(str, Enum):
    this = "this"
    following = "following"


class ReminderOut(ORMModel):
    id: uuid.UUID
    minutes_before: int
    remind_at: datetime
    sent_at: datetime | None


class MeetingLink(BaseModel):
    """A Meet Mind meeting."""

    join_url: str
    join_code: str
    time_limit_minutes: int | None = None  # Meet Mind ends the meeting after this long


class ResponseIn(BaseModel):
    status: Literal["accepted", "declined", "tentative"]


class EventOut(ORMModel):
    id: uuid.UUID
    title: str
    description: str | None
    location: str | None
    start_at: datetime
    end_at: datetime
    all_day: bool
    timezone: str
    status: EventStatus
    calendar_id: uuid.UUID
    category_id: uuid.UUID | None
    calendar: CalendarOut
    category: CategoryOut | None
    attendees: list[AttendeeOut]
    reminders: list[ReminderOut]
    created_at: datetime
    updated_at: datetime
    # Recurrence. For an expanded occurrence `id` is the row that stores it (the series
    # master, or an edited-occurrence override) and `occurrence_id` is unique per instance.
    occurrence_id: str = ""
    rrule: str | None = None
    is_recurring: bool = False
    recurring_event_id: uuid.UUID | None = None
    original_start_at: datetime | None = None
    ical_uid: str | None = None
    # Meet Mind. `meeting` is null until the meeting exists: a series gets one per date.
    video_meeting: bool = False
    meeting: MeetingLink | None = None
    meeting_error: str | None = None  # the event was saved, but its meeting couldn't be created
    # Invitations: the viewer's own answer (null if not invited) and, for invited viewers, who runs the event.
    my_response: AttendeeStatus | None = None
    organizer: CalendarOwner | None = None
    # The viewer's access: owner | edit | view | invited | free_busy (free/busy instances are anonymized).
    access: AccessRole = "owner"


class ImportResult(BaseModel):
    created: int
    updated: int
    skipped: int
    errors: list[str]
