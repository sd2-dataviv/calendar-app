from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from app.models import Event


class EventLike(Protocol):
    all_day: bool
    start_at: datetime
    end_at: datetime


def utcnow() -> datetime:
    return datetime.now(UTC)


def local_day_bounds(day: date, tz_name: str) -> tuple[datetime, datetime]:
    """UTC [start, end) of a calendar day in the given time zone (DST-safe)."""
    tz = ZoneInfo(tz_name)
    start = datetime.combine(day, time.min, tzinfo=tz)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz)
    return start.astimezone(UTC), end.astimezone(UTC)


def normalize_all_day(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    """All-day events are stored as floating dates: UTC midnights, end exclusive."""
    s = datetime.combine(start.astimezone(UTC).date(), time.min, tzinfo=UTC)
    e_utc = end.astimezone(UTC)
    e = datetime.combine(e_utc.date(), time.min, tzinfo=UTC)
    if e_utc != e:  # round a non-midnight end up to the next day
        e += timedelta(days=1)
    if e <= s:
        e = s + timedelta(days=1)
    return s, e


def effective_start(event: Event) -> datetime:
    """The real instant an event starts. All-day events start at local midnight of their tz."""
    if event.all_day:
        return datetime.combine(event.start_at.date(), time.min, tzinfo=ZoneInfo(event.timezone)).astimezone(UTC)
    return event.start_at


def event_occurs_on(event: "Event | EventLike", day: date, tz_name: str) -> bool:
    """Works on rows and on serialized occurrences (anything with all_day/start_at/end_at)."""
    if event.all_day:
        return event.start_at.date() <= day < event.end_at.astimezone(UTC).date()
    start, end = local_day_bounds(day, tz_name)
    if event.start_at == event.end_at:
        return start <= event.start_at < end
    return event.start_at < end and event.end_at > start
