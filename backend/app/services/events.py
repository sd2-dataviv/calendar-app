import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, NotFoundError
from app.models import Event, EventAttendee, User
from app.models.enums import CalendarType, EventStatus
from app.repositories import calendars as cal_repo
from app.repositories import events as event_repo
from app.schemas.event import EventCreate, EventOut, EventUpdate, OccurrenceScope
from app.services import recurrence as rec
from app.services.reminders import sync_event_reminders
from app.services.time_utils import normalize_all_day

EventData = EventCreate | EventUpdate


# ---------------------------------------------------------------------------
# Response shaping
# ---------------------------------------------------------------------------
def to_out(event: Event, *, master: Event | None = None, occurrence_start: datetime | None = None) -> EventOut:
    """Serialize a row, or one expanded occurrence of a series master."""
    out = EventOut.model_validate(event)
    if occurrence_start is not None:  # virtual occurrence of a master
        duration = event.end_at - event.start_at
        return out.model_copy(
            update={
                "start_at": occurrence_start,
                "end_at": occurrence_start + duration,
                "occurrence_id": rec.occurrence_id(event.id, occurrence_start),
                "is_recurring": True,
                "recurring_event_id": event.id,
                "original_start_at": occurrence_start,
            }
        )
    if event.recurring_event_id is not None:  # edited occurrence
        return out.model_copy(
            update={
                "occurrence_id": rec.occurrence_id(event.recurring_event_id, event.original_start_at),
                "is_recurring": True,
                "rrule": master.rrule if master else None,
            }
        )
    return out.model_copy(update={"occurrence_id": str(event.id), "is_recurring": event.rrule is not None})


def _event_out(db: Session, event: Event) -> EventOut:
    master = db.get(Event, event.recurring_event_id) if event.recurring_event_id else None
    return to_out(event, master=master)


# ---------------------------------------------------------------------------
# Field helpers
# ---------------------------------------------------------------------------
def _resolve_refs(db: Session, user: User, data: EventData):
    calendar = (
        cal_repo.get_calendar(db, user.id, data.calendar_id)
        if data.calendar_id
        else cal_repo.get_default_calendar(db, user.id)
    )
    category = cal_repo.get_category(db, user.id, data.category_id) if data.category_id else None
    return calendar, category


def _times(data: EventData) -> tuple[datetime, datetime]:
    if data.all_day:
        return normalize_all_day(data.start_at, data.end_at)
    return data.start_at, data.end_at


def _apply_fields(db: Session, user: User, event: Event, data: EventData) -> None:
    calendar, category = _resolve_refs(db, user, data)
    start, end = _times(data)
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
    event.attendees.clear()
    for a in data.attendees:
        event.attendees.append(
            EventAttendee(email=a.email.lower(), name=a.name, response_status=a.response_status)
        )


def _set_rrule(event: Event, raw: str | None) -> None:
    """Validate and attach a recurrence rule (or clear it)."""
    if raw is None:
        event.rrule = None
        event.recurrence_until = None
        event.exdates = []
        return
    event.rrule = rec.normalize_rrule(raw, event.timezone, event.all_day)
    if rec.first_start(event) is None:
        raise rec.RecurrenceError("The recurrence rule produces no occurrences")
    event.recurrence_until = rec.series_until(event)


def _default_reminders(user: User, data: EventData) -> list[int]:
    if data.reminders is not None:
        return data.reminders
    default = user.preferences.default_reminder_minutes if user.preferences else None
    return [default] if default is not None and not data.all_day else []


def _new_event(db: Session, user: User, data: EventData) -> Event:
    event = Event(exdates=[])
    _apply_fields(db, user, event, data)
    return event


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------
def _check_range(start: datetime, end: datetime) -> None:
    if end <= start:
        raise AppError("`end` must be after `start`", code="invalid_range")
    if end - start > timedelta(days=settings.max_event_range_days):
        raise AppError(f"Range may not exceed {settings.max_event_range_days} days", code="invalid_range")


def expand_range(
    db: Session,
    user_id: uuid.UUID,
    start: datetime,
    end: datetime,
    *,
    calendar_ids: list[uuid.UUID] | None = None,
    category_ids: list[uuid.UUID] | None = None,
    calendar_type: CalendarType | None = None,
    statuses: list[EventStatus] | None = None,
) -> list[EventOut]:
    """All event instances intersecting [start, end), with recurring series expanded."""
    singles, masters, overrides = event_repo.range_candidates(
        db, user_id, start, end,
        calendar_ids=calendar_ids, category_ids=category_ids, calendar_type=calendar_type, statuses=statuses,
    )
    masters_by_id = {m.id: m for m in masters}
    # Every override of a visible master suppresses that master's generated occurrence,
    # whether or not the override itself is in range or passes the filters.
    overridden: dict[uuid.UUID, set[datetime]] = {}
    for o in event_repo.list_overrides(db, list(masters_by_id)):
        overridden.setdefault(o.recurring_event_id, set()).add(o.original_start_at)

    out = [to_out(e) for e in singles]
    for m in masters:
        for occ_start in rec.occurrences_between(m, start, end, skip=overridden.get(m.id)):
            out.append(to_out(m, occurrence_start=occ_start))
    missing_masters = {o.recurring_event_id for o in overrides} - set(masters_by_id)
    if missing_masters:
        for m in db.scalars(select(Event).where(Event.id.in_(missing_masters))):
            masters_by_id[m.id] = m
    out.extend(to_out(o, master=masters_by_id.get(o.recurring_event_id)) for o in overrides)
    out.sort(key=lambda e: (e.start_at, e.end_at, e.title))
    return out


def list_events(
    db: Session,
    user: User,
    start: datetime,
    end: datetime,
    *,
    calendar_ids: list[uuid.UUID] | None = None,
    category_ids: list[uuid.UUID] | None = None,
    calendar_type: CalendarType | None = None,
    statuses: list[EventStatus] | None = None,
) -> list[EventOut]:
    _check_range(start, end)
    return expand_range(
        db, user.id, start, end,
        calendar_ids=calendar_ids, category_ids=category_ids, calendar_type=calendar_type, statuses=statuses,
    )


def get_event(db: Session, user: User, event_id: uuid.UUID) -> EventOut:
    return _event_out(db, event_repo.get_event(db, user.id, event_id))


def find_conflicts(
    db: Session, user: User, start: datetime, end: datetime, exclude: set[str] | None = None
) -> list[EventOut]:
    """Timed, non-cancelled event instances that overlap [start, end)."""
    if end <= start:
        return []
    exclude = exclude or set()
    found = expand_range(db, user.id, start, end)
    return [
        e
        for e in found
        if not e.all_day
        and e.status != EventStatus.cancelled
        and e.start_at < end
        and e.end_at > start
        and e.occurrence_id not in exclude
        and str(e.id) not in exclude
        and (e.recurring_event_id is None or str(e.recurring_event_id) not in exclude)
    ]


# ---------------------------------------------------------------------------
# Mutations: whole events / series
# ---------------------------------------------------------------------------
def create_event(db: Session, user: User, data: EventCreate) -> EventOut:
    event = _new_event(db, user, data)
    _set_rrule(event, data.rrule)
    db.add(event)
    db.flush()
    sync_event_reminders(db, event, user.id, _default_reminders(user, data), start_changed=True)
    db.commit()
    db.refresh(event)
    return to_out(event)


def update_event(db: Session, user: User, event_id: uuid.UUID, data: EventUpdate) -> EventOut:
    """PUT on a row: a single event, a whole series ("all events"), or one edited occurrence."""
    event = event_repo.get_event(db, user.id, event_id)
    old = (event.start_at, event.end_at, event.all_day, event.timezone, event.rrule)
    _apply_fields(db, user, event, data)

    if event.recurring_event_id is not None:
        if data.rrule:
            raise AppError(
                "An edited occurrence cannot have its own recurrence; edit the series instead",
                code="override_recurrence",
            )
    else:
        new_rule = rec.normalize_rrule(data.rrule, event.timezone, event.all_day) if data.rrule else None
        timing_changed = old != (event.start_at, event.end_at, event.all_day, event.timezone, new_rule)
        if old[4] is not None and (new_rule is None or timing_changed):
            # The series' timing changed: edited/deleted occurrences no longer line up.
            db.execute(delete(Event).where(Event.recurring_event_id == event.id))
            event.exdates = []
        _set_rrule(event, data.rrule)

    start_changed = (event.start_at, event.all_day, event.timezone, event.rrule) != (old[0], old[2], old[3], old[4])
    db.flush()
    sync_event_reminders(db, event, user.id, data.reminders, start_changed=start_changed)
    db.commit()
    db.refresh(event)
    return _event_out(db, event)


def delete_event(db: Session, user: User, event_id: uuid.UUID) -> None:
    event = event_repo.get_event(db, user.id, event_id)
    if event.recurring_event_id is not None:
        # Deleting an edited occurrence removes that occurrence from the series too.
        master = db.get(Event, event.recurring_event_id)
        if master is not None:
            master.exdates = [*master.exdates, event.original_start_at]
            db.delete(event)
            db.flush()
            _after_series_shrunk(db, user, master)
            db.commit()
            return
    db.delete(event)  # overrides of a master are removed by ON DELETE CASCADE
    db.commit()


# ---------------------------------------------------------------------------
# Mutations: single occurrences of a series
# ---------------------------------------------------------------------------
def _load_occurrence(db: Session, user: User, series_id: uuid.UUID, key: str) -> tuple[Event, datetime, Event | None]:
    master = event_repo.get_event(db, user.id, series_id)
    if master.rrule is None:
        raise AppError("This event is not a recurring series", code="not_recurring")
    original = rec.parse_occurrence_key(key)
    override = event_repo.get_override(db, master.id, original)
    if override is None and (original in set(master.exdates) or not rec.is_occurrence(master, original)):
        raise NotFoundError("Occurrence not found in this series", code="occurrence_not_found")
    return master, original, override


def _after_series_shrunk(db: Session, user: User, master: Event) -> None:
    """Drop a series with no remaining occurrences; otherwise refresh its bounds and reminders."""
    has_override = db.scalar(select(Event.id).where(Event.recurring_event_id == master.id).limit(1))
    if rec.first_start(master) is None and not has_override:
        db.delete(master)
        return
    master.recurrence_until = rec.series_until(master)
    sync_event_reminders(db, master, user.id, None, start_changed=True)


def _truncate_series(db: Session, master: Event, before: datetime) -> None:
    """End `master` just before the occurrence at `before`, dropping later exceptions."""
    master.rrule = rec.with_parts(master.rrule, COUNT=None, UNTIL=rec.until_before(before))
    master.exdates = [d for d in master.exdates if d < before]
    db.execute(delete(Event).where(Event.recurring_event_id == master.id, Event.original_start_at >= before))
    master.recurrence_until = rec.series_until(master)


def update_occurrence(
    db: Session, user: User, series_id: uuid.UUID, key: str, data: EventUpdate, scope: OccurrenceScope
) -> EventOut:
    master, original, override = _load_occurrence(db, user, series_id, key)

    if scope == OccurrenceScope.this:
        old_start = override.start_at if override is not None else None
        if override is None:
            override = Event(recurring_event_id=master.id, original_start_at=original, exdates=[])
        _apply_fields(db, user, override, data)  # (queries: add to the session only once filled in)
        db.add(override)
        db.flush()
        reminders = data.reminders if data.reminders is not None else [r.minutes_before for r in master.reminders]
        sync_event_reminders(db, override, user.id, reminders, start_changed=old_start != override.start_at)
        # The master's own rolling reminders must now skip this occurrence.
        sync_event_reminders(db, master, user.id, None, start_changed=True)
        db.commit()
        db.refresh(override)
        return to_out(override, master=master)

    # scope == following
    first = rec.first_start(master)
    if first is not None and original <= first:
        return update_event(db, user, master.id, data)

    # Split: the old series ends before this occurrence; a new series starts here.
    old_rule, old_count = master.rrule, rec.rrule_parts(master.rrule).get("COUNT")
    before = rec.count_before(master, original)
    _truncate_series(db, master, original)

    new_rule = data.rrule
    if new_rule and old_count and rec.normalize_rrule(new_rule, data.timezone, data.all_day) == old_rule:
        remaining = max(1, int(old_count) - before)
        new_rule = rec.with_parts(old_rule, COUNT=str(remaining))
    new_series = _new_event(db, user, data)
    _set_rrule(new_series, new_rule)
    db.add(new_series)
    db.flush()
    reminders = data.reminders if data.reminders is not None else [r.minutes_before for r in master.reminders]
    sync_event_reminders(db, new_series, user.id, reminders, start_changed=True)
    _after_series_shrunk(db, user, master)
    db.commit()
    db.refresh(new_series)
    return to_out(new_series)


def delete_occurrence(db: Session, user: User, series_id: uuid.UUID, key: str, scope: OccurrenceScope) -> None:
    master, original, override = _load_occurrence(db, user, series_id, key)
    if scope == OccurrenceScope.this:
        if override is not None:
            db.delete(override)
        master.exdates = [*master.exdates, original]
    else:
        first = rec.first_start(master)
        if first is not None and original <= first:
            db.delete(master)
            db.commit()
            return
        _truncate_series(db, master, original)
    db.flush()
    _after_series_shrunk(db, user, master)
    db.commit()
