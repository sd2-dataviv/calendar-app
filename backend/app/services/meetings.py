"""Which Meet Mind meeting belongs to which event.

A meeting can be used once, so a series has one per date, stored under the series and the
occurrence's original start (which survives editing that one occurrence). Saving a series creates
the meeting for its next date; the others are created when the organizer asks for them.

Saving an event never fails because of Meet Mind: the error is reported next to the saved event.
"""
import uuid
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Event, EventMeeting, User
from app.models.enums import EventStatus
from app.schemas.event import MeetingLink
from app.services import meet_mind
from app.services import recurrence as rec
from app.services.meet_mind import MeetMindError
from app.services.time_utils import utcnow

MAX_CANCEL_CALLS = 5
Key = tuple[uuid.UUID, datetime | None]


def key_of(event: Event, occurrence: datetime | None = None) -> Key:
    if event.recurring_event_id is not None:
        return event.recurring_event_id, event.original_start_at
    return event.id, occurrence if event.rrule else None


def _find(db: Session, key: Key) -> EventMeeting | None:
    return db.scalar(
        select(EventMeeting).where(
            EventMeeting.event_id == key[0], EventMeeting.occurrence_start_at.is_not_distinct_from(key[1])
        )
    )


def link(row: EventMeeting) -> MeetingLink:
    return MeetingLink(
        join_url=meet_mind.join_url(row.join_code), join_code=row.join_code, time_limit_minutes=row.time_limit_minutes
    )


def links_for(db: Session, keys: set[Key]) -> dict[Key, MeetingLink]:
    if not keys:
        return {}
    rows = db.scalars(select(EventMeeting).where(EventMeeting.event_id.in_({k[0] for k in keys})))
    return {(r.event_id, r.occurrence_start_at): link(r) for r in rows}


def ensure(
    db: Session, user: User, token: str | None, event: Event, occurrence: datetime | None = None, *,
    replace_if_over: bool = False,
) -> tuple[EventMeeting, bool]:
    """The meeting of this event (or occurrence), created if needed, and whether it is new.

    With `replace_if_over` a meeting that has already been held is swapped for a fresh one.
    """
    key = key_of(event, occurrence)
    row = _find(db, key)
    if row is not None:
        if not replace_if_over:
            return row, False
        try:
            over = meet_mind.get(token, row.meeting_id).over
        except MeetMindError:
            over = False  # e.g. a co-editor, who can't look at the host's meeting: keep the link
        if not over:
            return row, False

    m = meet_mind.create(token, event.title)
    if row is not None:
        row.meeting_id, row.join_code, row.time_limit_minutes = m.id, m.join_code, m.time_limit_minutes
        row.created_by = user.id
        db.flush()
        return row, True
    row = EventMeeting(
        event_id=key[0], occurrence_start_at=key[1], meeting_id=m.id, join_code=m.join_code,
        time_limit_minutes=m.time_limit_minutes, created_by=user.id,
    )
    try:
        with db.begin_nested():
            db.add(row)
    except IntegrityError:  # two requests at once: keep the first one's meeting
        meet_mind.cancel_unused(token, m.id)
        winner = _find(db, key)
        if winner is None:
            raise
        return winner, False
    return row, True


def next_date(db: Session, event: Event) -> datetime | None:
    """The series' next occurrence that wasn't edited on its own (those have their own row)."""
    edited = set(db.scalars(select(Event.original_start_at).where(Event.recurring_event_id == event.id)))
    return rec.next_occurrence(event, utcnow(), skip=edited)


def _drop(db: Session, token: str | None, rows: list[EventMeeting]) -> None:
    for i, row in enumerate(rows):
        if i < MAX_CANCEL_CALLS:
            meet_mind.cancel_unused(token, row.meeting_id)
        db.delete(row)
    db.flush()


def _upcoming(db: Session, event_id: uuid.UUID) -> list[EventMeeting]:
    """The meeting of a single event, or those of a series' coming dates."""
    return list(db.scalars(select(EventMeeting).where(
        EventMeeting.event_id == event_id,
        or_(EventMeeting.occurrence_start_at.is_(None), EventMeeting.occurrence_start_at > utcnow()),
    )))


def drop_all(db: Session, token: str | None, event: Event) -> None:
    """The event is going away, or no longer has a video meeting."""
    if event.recurring_event_id is not None:
        row = _find(db, key_of(event))
        _drop(db, token, [row] if row else [])
    else:
        _drop(db, token, _upcoming(db, event.id))


def prune(db: Session, token: str | None, event: Event) -> None:
    """Drop the meetings of dates the event no longer has."""
    if event.recurring_event_id is not None:
        return
    if event.rrule:
        # A single event that now repeats: its meeting becomes the first date's.
        own, first = _find(db, (event.id, None)), rec.first_start(event)
        if own is not None and first is not None and _find(db, (event.id, first)) is None:
            own.occurrence_start_at = first
            db.flush()
    skipped = set(event.exdates or [])

    def gone(row: EventMeeting) -> bool:
        if not event.rrule or row.occurrence_start_at is None:
            return bool(event.rrule) or row.occurrence_start_at is not None
        return row.occurrence_start_at in skipped or not rec.is_occurrence(event, row.occurrence_start_at)

    _drop(db, token, [r for r in _upcoming(db, event.id) if gone(r)])


def after_save(db: Session, user: User, token: str | None, event: Event, *, moved: bool = False) -> str | None:
    """Bring the event's meetings in line with what was just saved. Returns what went wrong, if anything."""
    if not event.video_meeting:
        drop_all(db, token, event)
        return None
    prune(db, token, event)
    if event.status == EventStatus.cancelled:
        return None
    occurrence = None
    if event.rrule:
        occurrence = next_date(db, event)
        if occurrence is None:
            return None
    elif event.end_at <= utcnow():
        return None
    try:
        ensure(db, user, token, event, occurrence, replace_if_over=moved)
    except MeetMindError as exc:
        return str(exc)
    return None
