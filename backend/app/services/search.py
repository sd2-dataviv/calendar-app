from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Calendar, Event, Task, User
from app.repositories.events import owned_events


def _like(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def search(db: Session, user: User, q: str, limit: int = 20) -> tuple[list[Event], list[Task]]:
    pattern = _like(q.strip())
    events = list(
        db.scalars(
            owned_events()
            .where(
                Calendar.user_id == user.id,
                or_(
                    Event.title.ilike(pattern, escape="\\"),
                    Event.description.ilike(pattern, escape="\\"),
                    Event.location.ilike(pattern, escape="\\"),
                ),
            )
            .order_by(Event.start_at.desc())
            .limit(limit)
        ).unique()
    )
    tasks = list(
        db.scalars(
            select(Task)
            .where(
                Task.user_id == user.id,
                or_(
                    Task.title.ilike(pattern, escape="\\"),
                    Task.description.ilike(pattern, escape="\\"),
                ),
            )
            .order_by(Task.due_at.desc().nulls_last(), Task.created_at.desc())
            .limit(limit)
        )
    )
    return events, tasks
