"""Productivity analytics over a period: where time went, meeting load, focus time, tasks.

Only the user's own calendars count (shared calendars are other people's time). Cancelled
events are ignored; all-day events are counted but don't add hours.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import Task, User
from app.models.enums import EventStatus, TaskStatus
from app.schemas.analytics import AnalyticsOut, Breakdown, DayStat, TaskStats, Totals
from app.schemas.event import EventOut
from app.services.availability import WorkingHours, merge, subtract, windows
from app.services.events import expand_range
from app.services.time_utils import utcnow

MAX_RANGE = timedelta(days=366)
FOCUS_BLOCK = timedelta(hours=2)  # free stretches in working hours at least this long count as focus time
MEETING_CATEGORY = "meeting"


def is_meeting(e: EventOut) -> bool:
    return bool(e.attendees) or (e.category is not None and e.category.name.strip().lower() == MEETING_CATEGORY)


def _hours(td: timedelta) -> float:
    return round(td.total_seconds() / 3600, 2)


@dataclass
class _Core:
    events: list[EventOut] = field(default_factory=list)  # timed, clipped to the period
    all_day: int = 0
    intervals: list[tuple[datetime, datetime]] = field(default_factory=list)


def _collect(db: Session, user: User, start: datetime, end: datetime) -> _Core:
    core = _Core()
    for e in expand_range(db, user.id, start, end):
        if e.status == EventStatus.cancelled:
            continue
        if e.all_day:
            core.all_day += 1
            continue
        s, t = max(e.start_at, start), min(e.end_at, end)
        if t <= s:
            continue
        core.events.append(e.model_copy(update={"start_at": s, "end_at": t}))
        core.intervals.append((s, t))
    return core


def _focus(free: list[tuple[datetime, datetime]]) -> timedelta:
    return sum((e - s for s, e in free if e - s >= FOCUS_BLOCK), timedelta())


def _tasks_completed(db: Session, user: User, start: datetime, end: datetime) -> int:
    return db.scalar(
        select(func.count()).select_from(Task).where(
            Task.user_id == user.id, Task.completed_at >= start, Task.completed_at < end
        )
    ) or 0


def _totals(db: Session, user: User, start: datetime, end: datetime, tz: str, hours: WorkingHours) -> Totals:
    core = _collect(db, user, start, end)
    work = windows(start, end, tz, hours)
    return Totals(
        events=len(core.events) + core.all_day,
        event_hours=_hours(sum((e.end_at - e.start_at for e in core.events), timedelta())),
        meeting_hours=_hours(sum((e.end_at - e.start_at for e in core.events if is_meeting(e)), timedelta())),
        focus_hours=_hours(_focus(subtract(work, merge(core.intervals)))),
        tasks_completed=_tasks_completed(db, user, start, end),
    )


def _spread_by_hour(s: datetime, e: datetime, zone: ZoneInfo, buckets: list[float]) -> None:
    cur = s
    while cur < e:
        local = cur.astimezone(zone)
        nxt = min(e, cur + timedelta(minutes=60 - local.minute, seconds=-local.second))
        if nxt <= cur:
            nxt = min(e, cur + timedelta(hours=1))
        buckets[local.hour] += (nxt - cur).total_seconds() / 3600
        cur = nxt


def report(db: Session, user: User, start: datetime, end: datetime) -> AnalyticsOut:
    if end <= start:
        raise AppError("`end` must be after `start`", code="invalid_range")
    if end - start > MAX_RANGE:
        raise AppError("Reports cover at most 366 days", code="invalid_range")
    prefs = user.preferences
    tz = prefs.timezone if prefs else "UTC"
    zone = ZoneInfo(tz)
    hours = WorkingHours.of(prefs)

    core = _collect(db, user, start, end)
    busy = merge(core.intervals)
    work = windows(start, end, tz, hours)
    free_in_work = subtract(work, busy)
    work_total = sum((e - s for s, e in work), timedelta())
    busy_in_work = work_total - sum((e - s for s, e in free_in_work), timedelta())

    # Per-day rows for every local day of the period.
    days: dict[date, DayStat] = {}
    d, last = start.astimezone(zone).date(), (end - timedelta(microseconds=1)).astimezone(zone).date()
    while d <= last:
        days[d] = DayStat(date=d, event_hours=0, meeting_hours=0, events=0, tasks_completed=0)
        d += timedelta(days=1)

    by_weekday = [0.0] * 7
    by_hour = [0.0] * 24
    by_cal: dict = {}
    by_cat: dict = {}
    for e in core.events:
        span = e.end_at - e.start_at
        h = span.total_seconds() / 3600
        day = e.start_at.astimezone(zone).date()
        row = days.get(day)
        if row:
            row.event_hours += h
            row.events += 1
            if is_meeting(e):
                row.meeting_hours += h
        by_weekday[day.weekday()] += h
        _spread_by_hour(e.start_at, e.end_at, zone, by_hour)
        c = by_cal.setdefault(e.calendar_id, Breakdown(id=e.calendar_id, name=e.calendar.name,
                                                       color=e.calendar.color, hours=0, events=0))
        c.hours += h
        c.events += 1
        key = e.category.id if e.category else None
        k = by_cat.setdefault(key, Breakdown(
            id=key, name=e.category.name if e.category else "Uncategorized",
            color=e.category.color if e.category else "#94a3b8", hours=0, events=0,
        ))
        k.hours += h
        k.events += 1

    completed_rows = db.execute(
        select(Task.completed_at).where(Task.user_id == user.id, Task.completed_at >= start, Task.completed_at < end)
    ).scalars()
    for ts in completed_rows:
        row = days.get(ts.astimezone(zone).date())
        if row:
            row.tasks_completed += 1

    for row in days.values():
        row.event_hours = round(row.event_hours, 2)
        row.meeting_hours = round(row.meeting_hours, 2)
    for b in (*by_cal.values(), *by_cat.values()):
        b.hours = round(b.hours, 2)

    now = utcnow()
    due_in = and_(Task.user_id == user.id, Task.due_at >= start, Task.due_at < end)
    count = lambda *w: db.scalar(select(func.count()).select_from(Task).where(*w)) or 0  # noqa: E731
    due = count(due_in)
    on_time = count(due_in, Task.completed_at.is_not(None), Task.completed_at <= Task.due_at)
    missed = count(due_in, Task.status != TaskStatus.completed, Task.due_at < now)
    due_past = count(due_in, Task.due_at < now)
    tasks = TaskStats(
        created=count(Task.user_id == user.id, Task.created_at >= start, Task.created_at < end),
        completed=sum(r.tasks_completed for r in days.values()),
        due=due,
        completed_on_time=on_time,
        missed=missed,
        on_time_rate=round(min(on_time / due_past, 1.0), 3) if due_past else None,
    )

    totals = Totals(
        events=len(core.events) + core.all_day,
        event_hours=_hours(sum((e.end_at - e.start_at for e in core.events), timedelta())),
        meeting_hours=_hours(sum((e.end_at - e.start_at for e in core.events if is_meeting(e)), timedelta())),
        focus_hours=_hours(_focus(free_in_work)),
        tasks_completed=tasks.completed,
    )
    length = end - start
    daily = list(days.values())
    busiest = max(daily, key=lambda r: r.event_hours, default=None)
    return AnalyticsOut(
        start=start,
        end=end,
        timezone=tz,
        totals=totals,
        previous=_totals(db, user, start - length, start, tz, hours),
        all_day_events=core.all_day,
        avg_event_minutes=round(totals.event_hours * 60 / len(core.events), 1) if core.events else None,
        working_hours=_hours(work_total),
        busy_working_hours=_hours(busy_in_work),
        utilization=round(busy_in_work / work_total, 3) if work_total else None,
        busiest_day=busiest if busiest and busiest.event_hours > 0 else None,
        daily=daily,
        by_weekday=[round(x, 2) for x in by_weekday],
        by_hour=[round(x, 2) for x in by_hour],
        by_calendar=sorted(by_cal.values(), key=lambda b: -b.hours),
        by_category=sorted(by_cat.values(), key=lambda b: -b.hours),
        tasks=tasks,
    )
