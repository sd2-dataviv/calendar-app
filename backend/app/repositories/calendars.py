import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models import Calendar, EventCategory


def list_calendars(db: Session, user_id: uuid.UUID) -> list[Calendar]:
    stmt = (
        select(Calendar)
        .where(Calendar.user_id == user_id)
        .order_by(Calendar.is_default.desc(), Calendar.created_at)
    )
    return list(db.scalars(stmt))


def get_calendar(db: Session, user_id: uuid.UUID, calendar_id: uuid.UUID) -> Calendar:
    cal = db.scalar(select(Calendar).where(Calendar.id == calendar_id, Calendar.user_id == user_id))
    if cal is None:
        raise NotFoundError("Calendar not found")
    return cal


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
