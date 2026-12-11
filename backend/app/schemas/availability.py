from datetime import datetime

from pydantic import BaseModel


class TimeRange(BaseModel):
    start: datetime
    end: datetime


class Participant(BaseModel):
    email: str
    name: str | None = None
    included: bool
    reason: str | None = None


class AvailabilityOut(BaseModel):
    timezone: str
    duration_minutes: int
    slots: list[TimeRange]
    free_periods: list[TimeRange]
    participants: list[Participant] = []
    working_hours_only: bool = True
