import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, field_validator

from app.models.enums import CalendarViewName, Theme, TimeFormat
from app.schemas.common import NonBlankStr, ORMModel, TimeZoneName
from app.services.notify import CONFIGURABLE_TYPES, merge_channels

DayMinute = Annotated[int, Field(ge=0, le=1440, description="Minutes after local midnight")]


class Channel(BaseModel):
    email: bool | None = None
    browser: bool | None = None


class PreferencesOut(ORMModel):
    timezone: str
    week_start: int
    default_view: CalendarViewName
    time_format: TimeFormat
    default_reminder_minutes: int | None
    theme: Theme
    email_notifications: bool
    work_start_minutes: int
    work_end_minutes: int
    work_days: list[int]
    notification_channels: dict[str, dict[str, bool]]
    task_reminder_minutes: int
    quiet_hours_enabled: bool
    quiet_start_minutes: int
    quiet_end_minutes: int
    daily_agenda_enabled: bool
    weekly_report_enabled: bool
    digest_minutes: int

    @field_validator("notification_channels", mode="before")
    @classmethod
    def _effective(cls, v):
        return merge_channels(v)


class PreferencesUpdate(BaseModel):
    timezone: TimeZoneName | None = None
    week_start: int | None = Field(default=None, ge=0, le=1)
    default_view: CalendarViewName | None = None
    time_format: TimeFormat | None = None
    default_reminder_minutes: int | None = Field(default=None, ge=0, le=40320)
    theme: Theme | None = None
    email_notifications: bool | None = None
    work_start_minutes: DayMinute | None = None
    work_end_minutes: DayMinute | None = None
    work_days: list[int] | None = Field(default=None, max_length=7)
    notification_channels: dict[str, Channel] | None = None
    task_reminder_minutes: int | None = Field(default=None, ge=0, le=10080)
    quiet_hours_enabled: bool | None = None
    quiet_start_minutes: DayMinute | None = None
    quiet_end_minutes: DayMinute | None = None
    daily_agenda_enabled: bool | None = None
    weekly_report_enabled: bool | None = None
    digest_minutes: Annotated[int, Field(ge=0, le=1439)] | None = None

    @field_validator("work_days")
    @classmethod
    def _days(cls, v: list[int] | None):
        if v is None:
            return v
        if any(d < 1 or d > 7 for d in v):
            raise ValueError("Days are ISO weekdays: 1 (Monday) to 7 (Sunday)")
        return sorted(set(v))

    @field_validator("notification_channels")
    @classmethod
    def _types(cls, v: dict[str, Channel] | None):
        if v is None:
            return v
        unknown = set(v) - set(CONFIGURABLE_TYPES)
        if unknown:
            raise ValueError(f"Unknown notification type(s): {', '.join(sorted(unknown))}")
        return v


class UserOut(ORMModel):
    id: uuid.UUID
    email: str
    full_name: str
    created_at: datetime
    preferences: PreferencesOut


class UserUpdate(BaseModel):
    full_name: NonBlankStr | None = Field(default=None, max_length=120)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)
