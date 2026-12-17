import uuid
from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models import Calendar, Event, EventAttendee, User
from app.models.enums import AttendeeStatus, CalendarType, EventStatus
from app.repositories.calendars import Access, accessible_ids, calendar_access


def owned_events():
    """Base select for events joined to their calendar, for access filtering."""
    return select(Event).join(Calendar, Event.calendar_id == Calendar.id)


def get_event(
    db: Session, user_id: uuid.UUID, event_id: uuid.UUID, min_access: Access = Access.owner
) -> Event:
    ev, _ = get_event_with_access(db, user_id, event_id, min_access)
    return ev


def get_event_with_access(
    db: Session, user_id: uuid.UUID, event_id: uuid.UUID, min_access: Access = Access.owner
) -> tuple[Event, Access]:
    """The event and the user's access to it; 404 below `min_access`."""
    ev = db.get(Event, event_id)
    access = calendar_access(db, user_id, ev.calendar) if ev is not None else 0
    if ev is not None and access < Access.invited:
        user = db.get(User, user_id)
        # Also after declining, so they can change their mind.
        if user is not None and any(a.invited and a.email == user.email for a in ev.attendees):
            access = Access.invited
    if ev is None or access < min_access:
        raise NotFoundError("Event not found")
    return ev, Access(access)


def get_override(db: Session, master_id: uuid.UUID, original_start: datetime) -> Event | None:
    return db.scalar(
        select(Event).where(Event.recurring_event_id == master_id, Event.original_start_at == original_start)
    )


def list_overrides(db: Session, master_ids: list[uuid.UUID]) -> list[Event]:
    if not master_ids:
        return []
    return list(db.scalars(select(Event).where(Event.recurring_event_id.in_(master_ids))).unique())


def invited_ids(user_id: uuid.UUID):
    """Subquery of events the user was invited to and hasn't declined."""
    return (
        select(EventAttendee.event_id)
        .join(User, User.email == EventAttendee.email)
        .where(
            User.id == user_id,
            EventAttendee.invited_at.is_not(None),
            EventAttendee.response_status != AttendeeStatus.declined,
        )
    )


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
    min_access: Access = Access.owner,
    invited: bool = False,
):
    if min_access >= Access.owner:
        reach = Calendar.user_id == user_id
    else:
        reach = Event.calendar_id.in_(accessible_ids(user_id, min_access))
    stmt = stmt.where(or_(reach, Event.id.in_(invited_ids(user_id))) if invited else reach)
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
    min_access: Access = Access.owner,
    invited: bool = False,
) -> tuple[list[Event], list[Event], list[Event]]:
    """Rows that may produce occurrences in [start, end): (single events, series masters, overrides)."""
    f = lambda stmt: filtered(  # noqa: E731
        stmt, user_id, calendar_ids, category_ids, calendar_type, statuses, min_access, invited
    )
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
