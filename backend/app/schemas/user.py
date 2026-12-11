import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import CalendarViewName, Theme, TimeFormat
from app.schemas.common import NonBlankStr, ORMModel, TimeZoneName


class PreferencesOut(ORMModel):
    timezone: str
    week_start: int
    default_view: CalendarViewName
    time_format: TimeFormat
    default_reminder_minutes: int | None
    theme: Theme
    email_notifications: bool


class PreferencesUpdate(BaseModel):
    timezone: TimeZoneName | None = None
    week_start: int | None = Field(default=None, ge=0, le=1)
    default_view: CalendarViewName | None = None
    time_format: TimeFormat | None = None
    default_reminder_minutes: int | None = Field(default=None, ge=0, le=40320)
    theme: Theme | None = None
    email_notifications: bool | None = None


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
