"""Reminder scheduling and dispatch."""
import logging
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Event, Notification, Reminder, Task, UserPreferences
from app.models.enums import EventStatus, NotificationType, TaskStatus, TimeFormat
from app.services.time_utils import effective_start, utcnow

log = logging.getLogger(__name__)


def _new_reminder(user_id, start: datetime, minutes: int, now: datetime, **target) -> Reminder:
    remind_at = start - timedelta(minutes=minutes)
    sent_at = None
    if remind_at <= now:
        if start > now:
            remind_at = now  # lead time already passed but the event hasn't: notify right away
        else:
            sent_at = now  # event already started: keep the setting but never fire
    return Reminder(user_id=user_id, minutes_before=minutes, remind_at=remind_at, sent_at=sent_at, **target)


def sync_event_reminders(
    db: Session, event: Event, user_id, minutes: list[int] | None, *, start_changed: bool
) -> None:
    """Bring the event's reminder rows in line with `minutes`.

    minutes=None keeps the current set. If the start moved, every reminder is rebuilt;
    otherwise existing rows (and their sent state) are kept and only the diff is applied.
    """
    now = utcnow()
    current = {r.minutes_before: r for r in event.reminders}
    wanted = set(current) if minutes is None else set(minutes)
    start = effective_start(event)

    if start_changed:
        event.reminders.clear()
        db.flush()
        current = {}

    for m, r in list(current.items()):
        if m not in wanted:
            event.reminders.remove(r)
    for m in sorted(wanted - set(current)):
        event.reminders.append(_new_reminder(user_id, start, m, now))


def sync_task_reminder(db: Session, task: Task, *, due_changed: bool) -> None:
    """A task with a due date gets one reminder at its due time while not completed."""
    now = utcnow()
    if task.status == TaskStatus.completed or task.due_at is None:
        task.reminders.clear()
        return
    if due_changed or not task.reminders:
        task.reminders.clear()
        db.flush()
        if task.due_at > now:
            task.reminders.append(
                Reminder(user_id=task.user_id, minutes_before=0, remind_at=task.due_at)
            )


def _fmt_time(dt: datetime, tz_name: str, time_format: TimeFormat) -> str:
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


def dispatch_due_reminders(db: Session, now: datetime | None = None, batch_size: int = 500) -> int:
    """Turn due reminders into notifications. Idempotent and safe across concurrent workers."""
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
    created = 0
    for r in reminders:
        r.sent_at = now
        p = prefs.get(r.user_id)
        tz = p.timezone if p else "UTC"
        tf = p.time_format if p else TimeFormat.h12
        if r.event_id is not None:
            ev = db.get(Event, r.event_id)
            if ev is None or ev.status == EventStatus.cancelled:
                continue
            when = "All day" if ev.all_day else _fmt_time(ev.start_at, tz, tf)
            body = f"Starts {_lead_text(r.minutes_before)} · {when}"
            if ev.location:
                body += f" · {ev.location}"
            db.add(
                Notification(
                    user_id=r.user_id,
                    type=NotificationType.event_reminder,
                    title=ev.title,
                    body=body,
                    event_id=ev.id,
                )
            )
            created += 1
        elif r.task_id is not None:
            task = db.get(Task, r.task_id)
            if task is None or task.status == TaskStatus.completed:
                continue
            db.add(
                Notification(
                    user_id=r.user_id,
                    type=NotificationType.task_due,
                    title=f"Task due: {task.title}",
                    body=f"Due {_fmt_time(task.due_at, tz, tf)} · {task.priority.value} priority",
                    task_id=task.id,
                )
            )
            created += 1
    db.commit()
    if created:
        log.info("Dispatched %d reminder notification(s)", created)
    return created
