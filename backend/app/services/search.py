"""Search across events and tasks, with optional filters.

Without a date range, events are searched as stored rows (a recurring series appears once,
with its rule). With a full date range, recurring series are expanded so every matching
occurrence in the window is listed.
"""
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, UnprocessableError
from app.models import Event, EventAttendee, Task, User
from app.models.enums import EventStatus, TaskPriority, TaskStatus
from app.repositories import calendars as cal_repo
from app.repositories.calendars import Access
from app.repositories.events import filtered, owned_events
from app.schemas.dashboard import SearchResults
from app.schemas.event import EventOut
from app.services.events import access_to, decorate, enrich, expand_range, to_out


@dataclass
class SearchFilters:
    q: str = ""
    start: datetime | None = None
    end: datetime | None = None
    calendar_ids: list[uuid.UUID] = field(default_factory=list)
    category_ids: list[uuid.UUID] = field(default_factory=list)
    event_statuses: list[EventStatus] = field(default_factory=list)
    task_statuses: list[TaskStatus] = field(default_factory=list)
    priorities: list[TaskPriority] = field(default_factory=list)
    attendee: str = ""
    include_events: bool = True
    include_tasks: bool = True
    limit: int = 20
    offset: int = 0

    def has_criteria(self) -> bool:
        return bool(
            self.q or self.start or self.end or self.calendar_ids or self.category_ids or self.event_statuses
            or self.task_statuses or self.priorities or self.attendee
        )


def _like(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _event_text_match(pattern: str):
    return or_(
        Event.title.ilike(pattern, escape="\\"),
        Event.description.ilike(pattern, escape="\\"),
        Event.location.ilike(pattern, escape="\\"),
    )


def _attendee_match(pattern: str):
    return exists().where(EventAttendee.event_id == Event.id, EventAttendee.email.ilike(pattern, escape="\\"))


def _contains(haystack: str | None, needle: str) -> bool:
    return bool(haystack) and needle in haystack.casefold()


def _search_event_instances(db: Session, user: User, f: SearchFilters) -> tuple[list[EventOut], int]:
    assert f.start and f.end
    if f.end <= f.start:
        raise AppError("`end` must be after `start`", code="invalid_range")
    if f.end - f.start > timedelta(days=settings.max_event_range_days):
        raise AppError(f"Range may not exceed {settings.max_event_range_days} days", code="invalid_range")
    found = expand_range(
        db, user.id, f.start, f.end,
        calendar_ids=f.calendar_ids or None, category_ids=f.category_ids or None,
        statuses=f.event_statuses or None, min_access=Access.invited,
    )
    q, who = f.q.casefold(), f.attendee.casefold()
    hits = [
        e for e in found
        if (not q or _contains(e.title, q) or _contains(e.description, q) or _contains(e.location, q))
        and (not who or any(who in a.email for a in e.attendees))
    ]
    return hits[f.offset : f.offset + f.limit], len(hits)


def _search_event_rows(db: Session, user: User, f: SearchFilters) -> tuple[list[EventOut], int]:
    stmt = filtered(
        owned_events(), user.id, f.calendar_ids or None, f.category_ids or None, None, f.event_statuses or None,
        Access.view, invited=True,
    )
    if f.q:
        stmt = stmt.where(_event_text_match(_like(f.q)))
    if f.attendee:
        stmt = stmt.where(_attendee_match(_like(f.attendee)))
    if f.start:  # still running (or repeating) after `start`
        stmt = stmt.where(
            or_(
                Event.end_at > f.start,
                Event.start_at >= f.start,
                Event.rrule.is_not(None) & (Event.recurrence_until.is_(None) | (Event.recurrence_until > f.start)),
            )
        )
    if f.end:
        stmt = stmt.where(Event.start_at < f.end)
    total = db.scalar(select(func.count()).select_from(stmt.with_only_columns(Event.id).subquery())) or 0
    rows = list(db.scalars(stmt.order_by(Event.start_at.desc(), Event.id).limit(f.limit).offset(f.offset)).unique())
    master_ids = {e.recurring_event_id for e in rows if e.recurring_event_id}
    masters = {m.id: m for m in db.scalars(select(Event).where(Event.id.in_(master_ids)))} if master_ids else {}
    access = cal_repo.access_map(db, user.id)
    outs = [to_out(e, master=masters.get(e.recurring_event_id)) for e in rows]
    return enrich(db, user, [decorate(e, access_to(e, user, access)) for e in outs]), total


def _search_tasks(db: Session, user: User, f: SearchFilters) -> tuple[list[Task], int]:
    stmt = select(Task).where(Task.user_id == user.id)
    if f.q:
        p = _like(f.q)
        stmt = stmt.where(or_(Task.title.ilike(p, escape="\\"), Task.description.ilike(p, escape="\\")))
    if f.task_statuses:
        stmt = stmt.where(Task.status.in_(f.task_statuses))
    if f.priorities:
        stmt = stmt.where(Task.priority.in_(f.priorities))
    if f.calendar_ids:
        stmt = stmt.where(Task.calendar_id.in_(f.calendar_ids))
    if f.start:
        stmt = stmt.where(Task.due_at >= f.start)
    if f.end:
        stmt = stmt.where(Task.due_at < f.end)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(Task.due_at.desc().nulls_last(), Task.created_at.desc(), Task.id)
        .limit(f.limit)
        .offset(f.offset)
    )
    return list(rows), total


def search(db: Session, user: User, f: SearchFilters) -> SearchResults:
    f.q = f.q.strip()
    f.attendee = f.attendee.strip()
    if not f.has_criteria():
        raise UnprocessableError("Enter a search term or choose at least one filter", code="empty_search")
    # Filters that only make sense for one kind narrow the other kind out.
    event_only = bool(f.category_ids or f.event_statuses or f.attendee)
    task_only = bool(f.task_statuses or f.priorities)

    events: list[EventOut] = []
    tasks: list[Task] = []
    event_total = task_total = 0
    if f.include_events and not task_only:
        if f.start and f.end:
            events, event_total = _search_event_instances(db, user, f)
        else:
            events, event_total = _search_event_rows(db, user, f)
    if f.include_tasks and not event_only:
        tasks, task_total = _search_tasks(db, user, f)
    return SearchResults(
        query=f.q, events=events, tasks=tasks, event_total=event_total, task_total=task_total
    )

