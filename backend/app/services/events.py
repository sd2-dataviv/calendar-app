import uuid
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError
from app.models import Event, EventAttendee, User
from app.models.enums import CalendarType
from app.repositories import calendars as cal_repo
from app.repositories import events as event_repo
from app.schemas.event import EventCreate, EventUpdate
from app.services.reminders import sync_event_reminders
from app.services.time_utils import normalize_all_day


def _resolve_refs(db: Session, user: User, data: EventCreate | EventUpdate):
    calendar = (
        cal_repo.get_calendar(db, user.id, data.calendar_id)
        if data.calendar_id
        else cal_repo.get_default_calendar(db, user.id)
    )
    category = cal_repo.get_category(db, user.id, data.category_id) if data.category_id else None
    return calendar, category


def _times(data: EventCreate | EventUpdate) -> tuple[datetime, datetime]:
    if data.all_day:
        return normalize_all_day(data.start_at, data.end_at)
    return data.start_at, data.end_at


def _set_attendees(event: Event, data: EventCreate | EventUpdate) -> None:
    event.attendees.clear()
    for a in data.attendees:
        event.attendees.append(
            EventAttendee(email=a.email.lower(), name=a.name, response_status=a.response_status)
        )


def list_events(
    db: Session,
    user: User,
    start: datetime,
    end: datetime,
    *,
    calendar_ids: list[uuid.UUID] | None = None,
    category_id: uuid.UUID | None = None,
    calendar_type: CalendarType | None = None,
) -> list[Event]:
    if end <= start:
        raise AppError("`end` must be after `start`", code="invalid_range")
    if end - start > timedelta(days=settings.max_event_range_days):
        raise AppError(
            f"Range may not exceed {settings.max_event_range_days} days", code="invalid_range"
        )
    return event_repo.list_events_in_range(
        db, user.id, start, end,
        calendar_ids=calendar_ids, category_id=category_id, calendar_type=calendar_type,
    )


def create_event(db: Session, user: User, data: EventCreate) -> Event:
    calendar, category = _resolve_refs(db, user, data)
    start, end = _times(data)
    event = Event(
        calendar_id=calendar.id,
        category_id=category.id if category else None,
        title=data.title,
        description=data.description,
        location=data.location,
        start_at=start,
        end_at=end,
        all_day=data.all_day,
        timezone=data.timezone,
        status=data.status,
    )
    _set_attendees(event, data)
    reminders = data.reminders
    if reminders is None:
        default = user.preferences.default_reminder_minutes if user.preferences else None
        reminders = [default] if default is not None and not data.all_day else []
    sync_event_reminders(db, event, user.id, reminders, start_changed=True)
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def update_event(db: Session, user: User, event_id: uuid.UUID, data: EventUpdate) -> Event:
    event = event_repo.get_event(db, user.id, event_id)
    calendar, category = _resolve_refs(db, user, data)
    start, end = _times(data)
    start_changed = (
        event.start_at != start or event.all_day != data.all_day or event.timezone != data.timezone
    )
    event.calendar_id = calendar.id
    event.category_id = category.id if category else None
    event.title = data.title
    event.description = data.description
    event.location = data.location
    event.start_at = start
    event.end_at = end
    event.all_day = data.all_day
    event.timezone = data.timezone
    event.status = data.status
    _set_attendees(event, data)
    sync_event_reminders(db, event, user.id, data.reminders, start_changed=start_changed)
    db.commit()
    db.expire(event)
    return event_repo.get_event(db, user.id, event_id)


def delete_event(db: Session, user: User, event_id: uuid.UUID) -> None:
    event = event_repo.get_event(db, user.id, event_id)
    db.delete(event)
    db.commit()
