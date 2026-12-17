"""Free-time finder: the gaps in one or more people's calendars, within working hours.

Busy time is every timed, non-cancelled event (tentative included). All-day events don't
block time, as in most calendar apps. Other people are included only through calendars they
shared with the requester (free/busy is enough).
"""
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import Calendar, CalendarShare, User, UserPreferences
from app.models.enums import EventStatus
from app.repositories.calendars import Access
from app.schemas.availability import AvailabilityOut, Participant, TimeRange
from app.services.events import expand_range
from app.services.time_utils import utcnow

Interval = tuple[datetime, datetime]
MAX_RANGE = timedelta(days=31)
GRANULARITY = 15  # minutes; suggested starts are aligned to this
MAX_SLOTS_PER_DAY = 3


@dataclass
class WorkingHours:
    start_minutes: int = 540
    end_minutes: int = 1020
    days: tuple[int, ...] = (1, 2, 3, 4, 5)

    @classmethod
    def of(cls, prefs: UserPreferences | None) -> "WorkingHours":
        if prefs is None:
            return cls()
        return cls(prefs.work_start_minutes, prefs.work_end_minutes, tuple(prefs.work_days or ()))


def merge(intervals: Iterable[Interval]) -> list[Interval]:
    out: list[Interval] = []
    for s, e in sorted(intervals):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def subtract(windows: list[Interval], busy: list[Interval]) -> list[Interval]:
    """Parts of `windows` not covered by `busy` (both sorted; busy merged)."""
    free: list[Interval] = []
    for ws, we in windows:
        cur = ws
        for bs, be in busy:
            if be <= cur or bs >= we:
                continue
            if bs > cur:
                free.append((cur, bs))
            cur = max(cur, be)
            if cur >= we:
                break
        if cur < we:
            free.append((cur, we))
    return free


def _local_days(start: datetime, end: datetime, tz: ZoneInfo) -> list[date]:
    d, last = start.astimezone(tz).date(), end.astimezone(tz).date()
    days = []
    while d <= last:
        days.append(d)
        d += timedelta(days=1)
    return days


def _at(day: date, minutes: int, tz: ZoneInfo) -> datetime:
    if minutes >= 1440:
        return datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz)
    return datetime.combine(day, time(minutes // 60, minutes % 60), tzinfo=tz)


def windows(start: datetime, end: datetime, tz_name: str, hours: WorkingHours | None) -> list[Interval]:
    """The parts of [start, end) inside working hours (or all of it when hours is None)."""
    if hours is None:
        return [(start, end)] if end > start else []
    tz = ZoneInfo(tz_name)
    out = []
    for day in _local_days(start, end, tz):
        if day.isoweekday() not in hours.days or hours.end_minutes <= hours.start_minutes:
            continue
        ws, we = max(_at(day, hours.start_minutes, tz), start), min(_at(day, hours.end_minutes, tz), end)
        if we > ws:
            out.append((ws, we))
    return out


def busy_of(
    db: Session, viewer_id: uuid.UUID, start: datetime, end: datetime, calendar_ids: list[uuid.UUID] | None = None
) -> list[Interval]:
    """Busy intervals in the viewer's own calendars, or in the given calendars they can reach."""
    if calendar_ids is not None and not calendar_ids:
        return []
    found = expand_range(
        db, viewer_id, start, end,
        calendar_ids=calendar_ids,
        min_access=Access.free_busy if calendar_ids else Access.owner,
        invited=not calendar_ids,  # meetings they said yes (or nothing yet) to take up their time too
    )
    return merge(
        (max(e.start_at, start), min(e.end_at, end))
        for e in found
        if not e.all_day and e.status != EventStatus.cancelled and e.end_at > e.start_at
    )


def _ceil(dt: datetime, minutes: int = GRANULARITY) -> datetime:
    base = dt.replace(second=0, microsecond=0)
    if base < dt:
        base += timedelta(minutes=1)
    extra = (-base.minute) % minutes
    return base + timedelta(minutes=extra)


def _participants(db: Session, user: User, emails: list[str]) -> tuple[list[Participant], list[uuid.UUID]]:
    people: list[Participant] = []
    calendar_ids: list[uuid.UUID] = []
    for raw in dict.fromkeys(e.strip().lower() for e in emails if e.strip()):
        other = db.scalar(select(User).where(User.email == raw, User.is_active.is_(True)))
        if other is None:
            people.append(Participant(email=raw, included=False, reason="No My Calendar account uses this address"))
            continue
        if other.id == user.id:
            continue
        ids = list(
            db.scalars(
                select(Calendar.id)
                .join(CalendarShare, CalendarShare.calendar_id == Calendar.id)
                .where(Calendar.user_id == other.id, CalendarShare.user_id == user.id)
            )
        )
        if not ids:
            people.append(
                Participant(email=raw, name=other.full_name, included=False, reason="Hasn't shared a calendar with you")
            )
            continue
        calendar_ids.extend(ids)
        people.append(Participant(email=raw, name=other.full_name, included=True))
    return people, calendar_ids


def find_free_time(
    db: Session,
    user: User,
    start: datetime,
    end: datetime,
    duration_minutes: int,
    *,
    with_emails: list[str] | None = None,
    working_hours_only: bool = True,
    limit: int = 10,
) -> AvailabilityOut:
    if end <= start:
        raise AppError("`end` must be after `start`", code="invalid_range")
    if end - start > MAX_RANGE:
        raise AppError("Search at most 31 days at a time", code="invalid_range")
    tz = user.preferences.timezone if user.preferences else "UTC"
    start = max(start, _ceil(utcnow()))  # never suggest the past
    if end <= start:
        return AvailabilityOut(timezone=tz, duration_minutes=duration_minutes, slots=[], free_periods=[])
    people, shared_ids = _participants(db, user, with_emails or [])
    busy = merge(busy_of(db, user.id, start, end) + busy_of(db, user.id, start, end, shared_ids))
    hours = WorkingHours.of(user.preferences) if working_hours_only else None
    free = subtract(windows(start, end, tz, hours), busy)
    need = timedelta(minutes=duration_minutes)

    slots: list[TimeRange] = []
    per_day: dict[date, int] = {}
    zone = ZoneInfo(tz)
    step = max(need, timedelta(hours=2))  # spread suggestions out inside long gaps
    for fs, fe in free:
        s = _ceil(fs)
        while s + need <= fe and len(slots) < limit:
            day = s.astimezone(zone).date()
            if per_day.get(day, 0) >= MAX_SLOTS_PER_DAY:
                break
            per_day[day] = per_day.get(day, 0) + 1
            slots.append(TimeRange(start=s, end=s + need))
            s = _ceil(s + step)
        if len(slots) >= limit:
            break
    return AvailabilityOut(
        timezone=tz,
        duration_minutes=duration_minutes,
        slots=slots,
        free_periods=[TimeRange(start=s, end=e) for s, e in free if e - s >= need][:50],
        participants=people,
        working_hours_only=working_hours_only,
    )
