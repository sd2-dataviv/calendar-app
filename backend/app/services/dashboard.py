from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Task, User
from app.models.enums import TaskStatus
from app.repositories import notifications as notif_repo
from app.repositories.calendars import Access
from app.schemas.dashboard import DashboardSummary
from app.services.events import expand_range
from app.services.time_utils import event_occurs_on, local_day_bounds, utcnow

UPCOMING_DAYS = 7


def get_summary(db: Session, user: User) -> DashboardSummary:
    tz = user.preferences.timezone if user.preferences else "UTC"
    now = utcnow()
    today = now.astimezone(ZoneInfo(tz)).date()
    day_start, day_end = local_day_bounds(today, tz)
    horizon_end = local_day_bounds(today + timedelta(days=UPCOMING_DAYS), tz)[1]

    # Widen by a day each side so floating all-day events are caught, then filter precisely.
    # Recurring series are expanded into their individual occurrences. Cancelled events are
    # listed too (the UI strikes them through, as the calendar does) so they don't seem to vanish.
    # Calendars shared with the user (view or edit) and invitations are included, as on the calendar page.
    candidates = expand_range(
        db, user.id, day_start - timedelta(days=1), horizon_end + timedelta(days=1), min_access=Access.invited
    )
    today_events = [e for e in candidates if event_occurs_on(e, today, tz)]
    today_ids = {e.occurrence_id for e in today_events}
    upcoming = [
        e
        for e in candidates
        if e.occurrence_id not in today_ids
        and any(event_occurs_on(e, today + timedelta(days=d), tz) for d in range(1, UPCOMING_DAYS + 1))
    ][:20]

    open_filter = (Task.user_id == user.id, Task.status != TaskStatus.completed)
    overdue = list(
        db.scalars(
            select(Task).where(*open_filter, Task.due_at < now).order_by(Task.due_at).limit(20)
        )
    )
    due_today = list(
        db.scalars(
            select(Task)
            .where(*open_filter, Task.due_at >= now, Task.due_at < day_end)
            .order_by(Task.due_at)
            .limit(20)
        )
    )
    open_count = db.scalar(select(func.count()).select_from(Task).where(*open_filter)) or 0

    return DashboardSummary(
        timezone=tz,
        today_events=today_events,
        upcoming_events=upcoming,
        overdue_tasks=overdue,
        due_today_tasks=due_today,
        open_task_count=open_count,
        unread_notifications=notif_repo.count_unread(db, user.id),
    )
