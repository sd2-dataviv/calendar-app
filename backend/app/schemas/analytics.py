import uuid
from datetime import date, datetime

from pydantic import BaseModel


class Totals(BaseModel):
    events: int
    event_hours: float
    meeting_hours: float
    focus_hours: float
    tasks_completed: int


class Breakdown(BaseModel):
    id: uuid.UUID | None
    name: str
    color: str
    hours: float
    events: int


class DayStat(BaseModel):
    date: date
    event_hours: float
    meeting_hours: float
    events: int
    tasks_completed: int


class TaskStats(BaseModel):
    created: int
    completed: int
    due: int
    completed_on_time: int
    missed: int  # due in the period, already past due and still open
    on_time_rate: float | None  # completed on time / due and already past (None if none were due)


class AnalyticsOut(BaseModel):
    start: datetime
    end: datetime
    timezone: str
    totals: Totals
    previous: Totals  # the same-length period just before
    all_day_events: int
    avg_event_minutes: float | None
    working_hours: float  # working time in the period
    busy_working_hours: float  # booked time inside working hours
    utilization: float | None  # busy_working_hours / working_hours
    busiest_day: DayStat | None
    daily: list[DayStat]
    by_weekday: list[float]  # hours booked, Monday first
    by_hour: list[float]  # hours booked per local hour of day, 0-23
    by_calendar: list[Breakdown]
    by_category: list[Breakdown]
    tasks: TaskStats
