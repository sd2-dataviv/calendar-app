"""Reminder scheduling and dispatch.

Single events get one reminder row per lead time, fired once. A recurring series also
gets one row per lead time, but it *rolls*: after firing for one occurrence it is
re-armed for the next one (skipping deleted and individually edited occurrences, which
carry their own reminders).
"""
import logging
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Event, Notification, Reminder, Task, UserPreferences
from app.models.enums import EventStatus, NotificationType, TaskStatus, TimeFormat
from app.services import recurrence as rec
from app.services.notify import queue_email
from app.services.time_utils import effective_start, utcnow

log = logging.getLogger(__name__)


def _overridden_starts(db: Session, series: Event) -> set[datetime]:
    if series.id is None:
        return set()
    return set(db.scalars(select(Event.original_start_at).where(Event.recurring_event_id == series.id)))


def _arm(r: Reminder, occurrence_start: datetime | None, real_start: datetime | None, now: datetime) -> None:
    """Point `r` at an occurrence. Past lead time but future start => fire now; no start => retire."""
    r.occurrence_start_at = occurrence_start
    if real_start is None:
        r.remind_at, r.sent_at = now, now
        return
    remind_at = real_start - timedelta(minutes=r.minutes_before)
    if remind_at > now:
        r.remind_at, r.sent_at = remind_at, None
    elif real_start > now:
        r.remind_at, r.sent_at = now, None
    else:  # the event already started: keep the setting but never fire
        r.remind_at, r.sent_at = now, now


def _target(db: Session, event: Event, now: datetime) -> tuple[datetime | None, datetime | None]:
    """(occurrence start as stored, real start instant) of the next thing to remind about."""
    if event.rrule:
        occ = rec.next_occurrence(event, now, skip=_overridden_starts(db, event))
        return (occ, rec.effective_instant(event, occ)) if occ else (None, None)
    return event.start_at, effective_start(event)


def sync_event_reminders(
    db: Session, event: Event, user_id: uuid.UUID, minutes: list[int] | None, *, start_changed: bool
) -> None:
    """Bring the event's reminder rows in line with `minutes`.

    minutes=None keeps the current set. If the timing changed, every row is re-armed;
    otherwise existing rows (and their sent state) are kept and only the diff is applied.
    """
    now = utcnow()
    current = {r.minutes_before: r for r in event.reminders}
    wanted = set(current) if minutes is None else set(minutes)
    occ, real = _target(db, event, now)

    for m, r in list(current.items()):
        if m not in wanted:
            event.reminders.remove(r)
        elif start_changed:
            _arm(r, occ, real, now)
    for m in sorted(wanted - set(current)):
        r = Reminder(user_id=user_id, minutes_before=m, remind_at=now)
        _arm(r, occ, real, now)
        event.reminders.append(r)


def sync_task_reminder(db: Session, task: Task, *, due_changed: bool, lead_minutes: int = 0) -> None:
    """A task with a due date gets one reminder (at its due time, or `lead_minutes` before) while open."""
    now = utcnow()
    if task.status == TaskStatus.completed or task.due_at is None:
        task.reminders.clear()
        return
    if due_changed or not task.reminders:
        task.reminders.clear()
        db.flush()
        if task.due_at > now:
            remind_at = max(task.due_at - timedelta(minutes=lead_minutes), now)
            task.reminders.append(
                Reminder(
                    user_id=task.user_id, minutes_before=lead_minutes, remind_at=remind_at,
                    occurrence_start_at=task.due_at,
                )
            )


def fmt_time(dt: datetime, tz_name: str, time_format: TimeFormat) -> str:
    local = dt.astimezone(ZoneInfo(tz_name))
    if time_format == TimeFormat.h24:
        return local.strftime("%a %d %b, %H:%M")
    return local.strftime("%a %d %b, %I:%M %p").replace(" 0", " ")


def _lead_text(minutes: int) -> str:
    if minutes == 0:
        return "now"
    if minutes % 1440 == 0:
        d = minutes // 1440
        return f"in {d} day{'s' if d > 1 else ''}"
    if minutes % 60 == 0:
        h = minutes // 60
        return f"in {h} hour{'s' if h > 1 else ''}"
    return f"in {minutes} minute{'s' if minutes > 1 else ''}"


def dispatch_due_reminders(
    db: Session,
    now: datetime | None = None,
    batch_size: int = 500,
    email_queue: list[uuid.UUID] | None = None,
) -> int:
    """Turn due reminders into notifications. Idempotent and safe across concurrent workers.

    IDs of notifications that should also be e-mailed are appended to `email_queue`.
    """
    now = now or datetime.now(UTC)
    reminders = list(
        db.scalars(
            select(Reminder)
            .where(Reminder.sent_at.is_(None), Reminder.remind_at <= now)
            .order_by(Reminder.remind_at)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
    )
    if not reminders:
        return 0

    user_ids = {r.user_id for r in reminders}
    prefs = {
        p.user_id: p
        for p in db.scalars(select(UserPreferences).where(UserPreferences.user_id.in_(user_ids)))
    }
    created: list[Notification] = []
    for r in reminders:
        r.sent_at = now
        p = prefs.get(r.user_id)
        tz = p.timezone if p else "UTC"
        tf = p.time_format if p else TimeFormat.h12
        if r.event_id is not None:
            ev = db.get(Event, r.event_id)
            if ev is None:
                continue
            occ = r.occurrence_start_at or ev.start_at
            real = rec.effective_instant(ev, occ) if ev.rrule else effective_start(ev)
            if ev.status != EventStatus.cancelled:
                when = "All day" if ev.all_day else fmt_time(real, tz, tf)
                body = f"Starts {_lead_text(r.minutes_before)} · {when}"
                if ev.location:
                    body += f" · {ev.location}"
                n = Notification(
                    user_id=r.user_id,
                    type=NotificationType.event_reminder,
                    title=ev.title,
                    body=body,
                    event_id=ev.id,
                    occurrence_start_at=occ,
                )
                db.add(n)
                created.append(n)
            if ev.rrule:
                # Re-arm for the next occurrence that starts after both this one and now.
                nxt = rec.next_occurrence(ev, max(real, now), skip=_overridden_starts(db, ev))
                _arm(r, nxt, rec.effective_instant(ev, nxt) if nxt else None, now)
        elif r.task_id is not None:
            task = db.get(Task, r.task_id)
            if task is None or task.status == TaskStatus.completed:
                continue
            n = Notification(
                user_id=r.user_id,
                type=NotificationType.task_due,
                title=f"Task due: {task.title}",
                body=f"Due {_lead_text(r.minutes_before) if r.minutes_before else 'now'} · "
                f"{fmt_time(task.due_at, tz, tf)} · {task.priority.value} priority",
                task_id=task.id,
            )
            db.add(n)
            created.append(n)
    db.flush()
    for n in created:
        if queue_email(db, n, now, sending_now=email_queue is not None) and email_queue is not None:
            email_queue.append(n.id)
    db.commit()
    if created:
        log.info("Dispatched %d reminder notification(s)", len(created))
    return len(created)
