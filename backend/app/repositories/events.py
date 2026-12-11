import uuid
from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models import Calendar, Event
from app.models.enums import CalendarType


def owned_events():
    """Base select for events joined to their calendar, for ownership filtering."""
    return select(Event).join(Calendar, Event.calendar_id == Calendar.id)


def get_event(db: Session, user_id: uuid.UUID, event_id: uuid.UUID) -> Event:
    ev = db.scalar(owned_events().where(Event.id == event_id, Calendar.user_id == user_id))
    if ev is None:
        raise NotFoundError("Event not found")
    return ev


def overlaps(start: datetime, end: datetime):
    """Events intersecting [start, end). Zero-length events at `start` are included."""
    return and_(Event.start_at < end, or_(Event.end_at > start, Event.start_at >= start))


def list_events_in_range(
    db: Session,
    user_id: uuid.UUID,
    start: datetime,
    end: datetime,
    *,
    calendar_ids: list[uuid.UUID] | None = None,
    category_id: uuid.UUID | None = None,
    calendar_type: CalendarType | None = None,
) -> list[Event]:
    stmt = owned_events().where(Calendar.user_id == user_id, overlaps(start, end))
    if calendar_ids:
        stmt = stmt.where(Event.calendar_id.in_(calendar_ids))
    if category_id:
        stmt = stmt.where(Event.category_id == category_id)
    if calendar_type:
        stmt = stmt.where(Calendar.type == calendar_type)
    stmt = stmt.order_by(Event.start_at, Event.end_at)
    return list(db.scalars(stmt).unique())
