"""Calendars, categories and who may access which calendar.

Access levels, weakest first: free/busy < invited < view < edit < owner. `invited` is access to one
event (the user was invited to it), never to a whole calendar. A calendar the user has no
access to behaves as if it did not exist (404), and so does one they can see but not change
when they try to change it.
"""
import enum
import uuid

from sqlalchemy import literal, select, union_all
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models import Calendar, CalendarShare, EventCategory
from app.models.enums import ShareRole


class Access(enum.IntEnum):
    free_busy = 1
    invited = 2
    view = 3
    edit = 4
    owner = 5


ROLE_ACCESS = {ShareRole.free_busy: Access.free_busy, ShareRole.view: Access.view, ShareRole.edit: Access.edit}


def _roles_at_least(min_access: Access) -> list[ShareRole]:
    return [role for role, acc in ROLE_ACCESS.items() if acc >= min_access]


def accessible_ids(user_id: uuid.UUID, min_access: Access = Access.free_busy):
    """Subquery of calendar ids the user reaches with at least `min_access`."""
    own = select(Calendar.id).where(Calendar.user_id == user_id)
    if min_access >= Access.owner:
        return own
    shared = select(CalendarShare.calendar_id).where(
        CalendarShare.user_id == user_id, CalendarShare.role.in_(_roles_at_least(min_access))
    )
    return union_all(own, shared)


def access_map(db: Session, user_id: uuid.UUID) -> dict[uuid.UUID, Access]:
    """Every calendar the user can reach, with their access level."""
    own = select(Calendar.id, literal("owner")).where(Calendar.user_id == user_id)
    shared = select(CalendarShare.calendar_id, CalendarShare.role).where(CalendarShare.user_id == user_id)
    out: dict[uuid.UUID, Access] = {}
    for cal_id, role in db.execute(union_all(own, shared)):
        out[cal_id] = Access.owner if role == "owner" else ROLE_ACCESS[ShareRole(role)]
    return out


def list_calendars(db: Session, user_id: uuid.UUID) -> list[Calendar]:
    """The user's own calendars (default first)."""
    stmt = (
        select(Calendar)
        .where(Calendar.user_id == user_id)
        .order_by(Calendar.is_default.desc(), Calendar.created_at)
    )
    return list(db.scalars(stmt))


def list_shared_with(db: Session, user_id: uuid.UUID) -> list[tuple[Calendar, CalendarShare]]:
    """Calendars other people shared with the user, with the share granting access."""
    stmt = (
        select(Calendar, CalendarShare)
        .join(CalendarShare, CalendarShare.calendar_id == Calendar.id)
        .where(CalendarShare.user_id == user_id)
        .order_by(CalendarShare.created_at)
    )
    return [(c, s) for c, s in db.execute(stmt)]


def get_calendar(
    db: Session, user_id: uuid.UUID, calendar_id: uuid.UUID, min_access: Access = Access.owner
) -> Calendar:
    cal = db.get(Calendar, calendar_id)
    if cal is None or calendar_access(db, user_id, cal) < min_access:
        raise NotFoundError("Calendar not found")
    return cal


def calendar_access(db: Session, user_id: uuid.UUID, cal: Calendar) -> int:
    """The user's access level to `cal` (0 = none)."""
    if cal.user_id == user_id:
        return Access.owner
    role = db.scalar(
        select(CalendarShare.role).where(CalendarShare.calendar_id == cal.id, CalendarShare.user_id == user_id)
    )
    return ROLE_ACCESS[role] if role is not None else 0


def get_default_calendar(db: Session, user_id: uuid.UUID) -> Calendar:
    cal = db.scalar(
        select(Calendar)
        .where(Calendar.user_id == user_id)
        .order_by(Calendar.is_default.desc(), Calendar.created_at)
        .limit(1)
    )
    if cal is None:
        raise NotFoundError("No calendar found for user")
    return cal


def list_categories(db: Session, user_id: uuid.UUID) -> list[EventCategory]:
    stmt = (
        select(EventCategory)
        .where(EventCategory.user_id == user_id)
        .order_by(EventCategory.created_at, EventCategory.name)
    )
    return list(db.scalars(stmt))


def get_category(db: Session, user_id: uuid.UUID, category_id: uuid.UUID) -> EventCategory:
    cat = db.scalar(
        select(EventCategory).where(EventCategory.id == category_id, EventCategory.user_id == user_id)
    )
    if cat is None:
        raise NotFoundError("Category not found")
    return cat
