"""Daily agenda and weekly productivity report, sent at the user's chosen local time.

Each lands in the notification list and, if the user has e-mail on, in their inbox.
"""
import logging
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Notification, Task, User, UserPreferences
from app.models.enums import EventStatus, NotificationType, TaskStatus, TimeFormat
from app.repositories.calendars import Access
from app.services.analytics import report
from app.services.events import expand_range
from app.services.notify import queue_email
from app.services.time_utils import event_occurs_on, local_day_bounds, utcnow

log = logging.getLogger(__name__)


def _clock(dt: datetime, zone: ZoneInfo, tf: TimeFormat) -> str:
    local = dt.astimezone(zone)
    return local.strftime("%H:%M") if tf == TimeFormat.h24 else local.strftime("%I:%M %p").lstrip("0")


def agenda_text(db: Session, user: User, day) -> tuple[str, str]:
    prefs = user.preferences
    tz = prefs.timezone
    zone = ZoneInfo(tz)
    start, end = local_day_bounds(day, tz)
    events = [
        e for e in expand_range(db, user.id, start - timedelta(days=1), end + timedelta(days=1), min_access=Access.invited)
        if e.status != EventStatus.cancelled and event_occurs_on(e, day, tz)
    ]
    lines = []
    for e in events:
        when = "All day" if e.all_day else f"{_clock(e.start_at, zone, prefs.time_format)}–" \
            f"{_clock(e.end_at, zone, prefs.time_format)}"
        where = f" · {e.location}" if e.location else ""
        lines.append(f"{when}  {e.title}{where}")
    if not lines:
        lines.append("Nothing scheduled today.")
    open_ = (Task.user_id == user.id, Task.status != TaskStatus.completed)
    due = list(db.scalars(select(Task.title).where(*open_, Task.due_at >= start, Task.due_at < end).limit(10)))
    overdue = len(list(db.scalars(select(Task.id).where(*open_, Task.due_at < start))))
    if due:
        lines.append("")
        lines.append("Tasks due today: " + ", ".join(due))
    if overdue:
        lines.append(f"Overdue tasks: {overdue}")
    n = len(events)
    title = f"Your agenda for {day.strftime('%a %d %b')} · {n} event{'s' if n != 1 else ''}"
    return title, "\n".join(lines)


def report_text(db: Session, user: User, day) -> tuple[str, str]:
    tz = user.preferences.timezone
    end = local_day_bounds(day, tz)[0]
    start = local_day_bounds(day - timedelta(days=7), tz)[0]
    r = report(db, user, start, end)
    t, p = r.totals, r.previous

    def delta(cur: float, prev: float, unit: str = "h") -> str:
        if not prev:
            return ""
        diff = cur - prev
        return f" ({'+' if diff >= 0 else '−'}{abs(diff):g}{unit} vs. the week before)"

    lines = [
        f"Events: {t.events}",
        f"Time booked: {t.event_hours:g} h{delta(t.event_hours, p.event_hours)}",
        f"Meetings: {t.meeting_hours:g} h{delta(t.meeting_hours, p.meeting_hours)}",
        f"Focus time (2 h+ free blocks in working hours): {t.focus_hours:g} h",
        f"Tasks completed: {t.tasks_completed}{delta(t.tasks_completed, p.tasks_completed, '')}",
    ]
    if r.tasks.on_time_rate is not None:
        lines.append(f"Tasks done on time: {round(r.tasks.on_time_rate * 100)}%")
    if r.busiest_day:
        lines.append(f"Busiest day: {r.busiest_day.date.strftime('%A')} ({r.busiest_day.event_hours:g} h)")
    title = f"Your week in review · {start.astimezone(ZoneInfo(tz)).strftime('%d %b')} – " \
        f"{(day - timedelta(days=1)).strftime('%d %b')}"
    return title, "\n".join(lines)


def _report_day(prefs: UserPreferences) -> int:
    """ISO weekday the weekly report goes out: the first day of the user's week."""
    return 7 if prefs.week_start == 0 else 1


def send_digests(db: Session, now: datetime | None = None, email_queue: list[uuid.UUID] | None = None) -> int:
    """Create due agendas / reports. Idempotent per local day; safe across concurrent workers."""
    now = now or utcnow()
    prefs_rows = list(
        db.scalars(
            select(UserPreferences)
            .where(or_(UserPreferences.daily_agenda_enabled, UserPreferences.weekly_report_enabled))
            .with_for_update(skip_locked=True)
        )
    )
    created: list[Notification] = []
    for prefs in prefs_rows:
        local = now.astimezone(ZoneInfo(prefs.timezone))
        if local.hour * 60 + local.minute < prefs.digest_minutes:
            continue
        today = local.date()
        user = db.get(User, prefs.user_id)
        if user is None or not user.is_active:
            continue
        if prefs.daily_agenda_enabled and prefs.last_agenda_on != today:
            title, body = agenda_text(db, user, today)
            created.append(Notification(user_id=user.id, type=NotificationType.daily_agenda, title=title, body=body))
            prefs.last_agenda_on = today
        if (
            prefs.weekly_report_enabled
            and today.isoweekday() == _report_day(prefs)
            and prefs.last_report_on != today
        ):
            title, body = report_text(db, user, today)
            created.append(Notification(user_id=user.id, type=NotificationType.weekly_report, title=title, body=body))
            prefs.last_report_on = today
    db.add_all(created)
    db.flush()
    for n in created:
        if queue_email(db, n, now, sending_now=email_queue is not None) and email_queue is not None:
            email_queue.append(n.id)
    db.commit()
    if created:
        log.info("Created %d digest notification(s)", len(created))
    return len(created)
