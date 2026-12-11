import uuid
from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models import Calendar, Event
from app.models.enums import CalendarType, EventStatus


def owned_events():
    """Base select for events joined to their calendar, for ownership filtering."""
    return select(Event).join(Calendar, Event.calendar_id == Calendar.id)


def get_event(db: Session, user_id: uuid.UUID, event_id: uuid.UUID) -> Event:
    ev = db.scalar(owned_events().where(Event.id == event_id, Calendar.user_id == user_id))
    if ev is None:
        raise NotFoundError("Event not found")
    return ev


def get_override(db: Session, master_id: uuid.UUID, original_start: datetime) -> Event | None:
    return db.scalar(
        select(Event).where(Event.recurring_event_id == master_id, Event.original_start_at == original_start)
    )


def list_overrides(db: Session, master_ids: list[uuid.UUID]) -> list[Event]:
    if not master_ids:
        return []
    return list(db.scalars(select(Event).where(Event.recurring_event_id.in_(master_ids))).unique())


def overlaps(start: datetime, end: datetime):
    """Events intersecting [start, end). Zero-length events at `start` are included."""
    return and_(Event.start_at < end, or_(Event.end_at > start, Event.start_at >= start))


def filtered(
    stmt,
    user_id: uuid.UUID,
    calendar_ids: list[uuid.UUID] | None,
    category_ids: list[uuid.UUID] | None,
    calendar_type: CalendarType | None,
    statuses: list[EventStatus] | None,
):
    stmt = stmt.where(Calendar.user_id == user_id)
    if calendar_ids:
        stmt = stmt.where(Event.calendar_id.in_(calendar_ids))
    if category_ids:
        stmt = stmt.where(Event.category_id.in_(category_ids))
    if calendar_type:
        stmt = stmt.where(Calendar.type == calendar_type)
    if statuses:
        stmt = stmt.where(Event.status.in_(statuses))
    return stmt


def range_candidates(
    db: Session,
    user_id: uuid.UUID,
    start: datetime,
    end: datetime,
    *,
    calendar_ids: list[uuid.UUID] | None = None,
    category_ids: list[uuid.UUID] | None = None,
    calendar_type: CalendarType | None = None,
    statuses: list[EventStatus] | None = None,
) -> tuple[list[Event], list[Event], list[Event]]:
    """Rows that may produce occurrences in [start, end): (single events, series masters, overrides)."""
    f = lambda stmt: filtered(stmt, user_id, calendar_ids, category_ids, calendar_type, statuses)  # noqa: E731
    singles = db.scalars(
        f(owned_events()).where(Event.rrule.is_(None), Event.recurring_event_id.is_(None), overlaps(start, end))
    ).unique()
    masters = db.scalars(
        f(owned_events()).where(
            Event.rrule.is_not(None),
            Event.start_at < end,
            or_(Event.recurrence_until.is_(None), Event.recurrence_until > start),
        )
    ).unique()
    overrides = db.scalars(
        f(owned_events()).where(Event.recurring_event_id.is_not(None), overlaps(start, end))
    ).unique()
    return list(singles), list(masters), list(overrides)
