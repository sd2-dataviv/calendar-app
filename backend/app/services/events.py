import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, NotFoundError, UnavailableError
from app.models import Calendar, Event, EventAttendee, Reminder, User
from app.models.enums import AttendeeStatus, CalendarType, EventStatus
from app.repositories import calendars as cal_repo
from app.repositories import events as event_repo
from app.repositories.calendars import Access
from app.schemas.calendar import CalendarOwner
from app.schemas.event import EventCreate, EventOut, EventUpdate, OccurrenceScope
from app.services import invitations, meetings
from app.services import recurrence as rec
from app.services.meet_mind import MeetMindError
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


def decorate(out: EventOut, access: Access) -> EventOut:
    """Tag an instance with the viewer's access; strip details a free/busy viewer may not see."""
    update_: dict = {"access": access.name, "calendar": out.calendar.model_copy(update={"access_role": access.name})}
    if access == Access.free_busy:
        update_.update(
            title="Busy", description=None, location=None, attendees=[], reminders=[], category=None,
            category_id=None, rrule=None, ical_uid=None, status=EventStatus.confirmed, video_meeting=False,
        )
    elif access == Access.invited:
        # Reminders and categories are the organizer's own, and so is what they call their calendar.
        update_.update(
            reminders=[], category=None, category_id=None,
            calendar=update_["calendar"].model_copy(update={"name": "Invitation", "is_default": False}),
        )
    elif access < Access.owner:
        update_["reminders"] = []  # reminders belong to the calendar's owner
    return out.model_copy(update=update_)


def enrich(db: Session, viewer: User, outs: list[EventOut]) -> list[EventOut]:
    """Add what lives outside the event row: meeting links, the viewer's own answer, the organizer."""
    def key(e: EventOut) -> meetings.Key:
        return (e.recurring_event_id, e.original_start_at) if e.recurring_event_id else (e.id, None)

    links = meetings.links_for(db, {key(e) for e in outs if e.video_meeting})
    calendar_ids = {e.calendar_id for e in outs if e.access == Access.invited.name}
    owners = {
        cal_id: CalendarOwner(id=u.id, full_name=u.full_name, email=u.email)
        for cal_id, u in db.execute(
            select(Calendar.id, User).join(User, User.id == Calendar.user_id).where(Calendar.id.in_(calendar_ids))
        )
    } if calendar_ids else {}
    out = []
    for e in outs:
        mine = next((a for a in e.attendees if a.invited and a.email == viewer.email), None)
        out.append(e.model_copy(update={
            "meeting": links.get(key(e)) if e.video_meeting else None,
            "my_response": mine.response_status if mine else None,
            "organizer": owners.get(e.calendar_id) if e.access == Access.invited.name else None,
        }))
    return out


def access_to(e: EventOut, viewer: User, by_calendar: dict[uuid.UUID, Access]) -> Access:
    """The viewer's access to an event found by a query that includes invitations."""
    access = by_calendar.get(e.calendar_id, 0)
    if access < Access.invited and any(a.invited and a.email == viewer.email for a in e.attendees):
        return Access.invited
    return Access(access)


def _event_out(
    db: Session, viewer: User, event: Event, access: Access = Access.owner, *, meeting_error: str | None = None
) -> EventOut:
    master = db.get(Event, event.recurring_event_id) if event.recurring_event_id else None
    (out,) = enrich(db, viewer, [decorate(to_out(event, master=master), access)])
    return out.model_copy(update={"meeting_error": meeting_error})


# ---------------------------------------------------------------------------
# Field helpers
# ---------------------------------------------------------------------------
def _resolve_refs(db: Session, user: User, data: EventData) -> tuple[Calendar, object]:
    """Target calendar (the user must be able to edit it) and category (the calendar owner's)."""
    calendar = (
        cal_repo.get_calendar(db, user.id, data.calendar_id, Access.edit)
        if data.calendar_id
        else cal_repo.get_default_calendar(db, user.id)
    )
    category = cal_repo.get_category(db, calendar.user_id, data.category_id) if data.category_id else None
    return calendar, category


def _times(data: EventData) -> tuple[datetime, datetime]:
    if data.all_day:
        return normalize_all_day(data.start_at, data.end_at)
    return data.start_at, data.end_at


def _apply_fields(
    db: Session, user: User, event: Event, data: EventData, *, like: Event | None = None
) -> Calendar:
    """Copy the payload onto `event`; returns the target calendar.

    `like`: the series a new row is split off from (its invitations and answers carry over).
    """
    known = {
        a.email: (a.response_status, a.invited_at, a.invited_via) for a in (like or event).attendees if a.invited
    }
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
    if data.video_meeting is not None:
        event.video_meeting = data.video_meeting
    elif like is not None:
        event.video_meeting = like.video_meeting
    event.attendees.clear()
    for a in data.attendees:
        answer, invited_at, invited_via = known.get(
            a.email.lower(), (a.response_status or AttendeeStatus.needs_action, None, None)
        )
        event.attendees.append(EventAttendee(
            email=a.email.lower(), name=a.name, response_status=answer, invited_at=invited_at, invited_via=invited_via,
        ))
    return calendar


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


def _reminders_for(db: Session, user: User, owner_id: uuid.UUID, data: EventData, *, new: bool) -> list[int] | None:
    """Reminders belong to the calendar's owner: someone else editing keeps the owner's set."""
    if owner_id == user.id:
        return _default_reminders(user, data) if new else data.reminders
    if not new:
        return None
    owner = db.get(User, owner_id)
    default = owner.preferences.default_reminder_minutes if owner and owner.preferences else None
    return [default] if default is not None and not data.all_day else []


def _new_event(db: Session, user: User, data: EventData, *, like: Event | None = None) -> tuple[Event, Calendar]:
    event = Event(exdates=[], video_meeting=False)
    calendar = _apply_fields(db, user, event, data, like=like)
    return event, calendar


def _announce(
    db: Session, user: User, token: str | None, event: Event, before: invitations.Before | None
) -> str | None:
    """Meeting first, then invitations, so they carry its link. Returns the meeting's error, if any."""
    db.flush()
    db.refresh(event, ["calendar", "created_at", "updated_at"])
    moved = before is not None and before.when != invitations.timing(event)
    error = meetings.after_save(db, user, token, event, moved=moved)
    occurrence = meetings.next_date(db, event) if event.rrule else None
    key = meetings.key_of(event, occurrence)
    link = meetings.links_for(db, {key}).get(key) if event.video_meeting else None
    invitations.process(db, user, event, before, link, occurrence)
    return error


def _move_reminders(db: Session, event: Event, owner_id: uuid.UUID) -> None:
    """The event changed hands (moved to someone else's calendar): its reminders follow."""
    overrides = select(Event.id).where(Event.recurring_event_id == event.id)
    db.execute(
        update(Reminder)
        .where(or_(Reminder.event_id == event.id, Reminder.event_id.in_(overrides)))
        .values(user_id=owner_id)
        .execution_options(synchronize_session="fetch")
    )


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
    min_access: Access = Access.owner,
    invited: bool | None = None,
) -> list[EventOut]:
    """All event instances intersecting [start, end), with recurring series expanded.

    `min_access` widens the search from the user's own calendars to calendars shared with
    them at that level or above. Free/busy-only instances come back as anonymous "Busy" blocks.
    `invited` adds other people's events the user was invited to and hasn't declined
    (default: when `min_access` allows it).
    """
    if invited is None:
        invited = min_access <= Access.invited
    singles, masters, overrides = event_repo.range_candidates(
        db, user_id, start, end,
        calendar_ids=calendar_ids, category_ids=category_ids, calendar_type=calendar_type, statuses=statuses,
        min_access=min_access, invited=invited,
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
    viewer = db.get(User, user_id)
    if min_access < Access.owner or invited:
        by_calendar = cal_repo.access_map(db, user_id)
        seen = [(e, access_to(e, viewer, by_calendar)) for e in out]
        out = [
            decorate(e, access)
            for e, access in seen
            if not (access == Access.free_busy and e.status == EventStatus.cancelled)
        ]
    else:
        out = [decorate(e, Access.owner) for e in out]
    out.sort(key=lambda e: (e.start_at, e.end_at, e.title))
    return enrich(db, viewer, out)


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
        min_access=Access.free_busy,
    )


def get_event(db: Session, user: User, event_id: uuid.UUID) -> EventOut:
    event, access = event_repo.get_event_with_access(db, user.id, event_id, Access.free_busy)
    return _event_out(db, user, event, access)


def get_occurrence(db: Session, user: User, series_id: uuid.UUID, key: str) -> EventOut:
    """One date of a series, as the calendar shows it."""
    master, access = event_repo.get_event_with_access(db, user.id, series_id, Access.free_busy)
    original, override = _find_occurrence(db, master, key)
    if override is not None:
        return get_event(db, user, override.id)
    (out,) = enrich(db, user, [decorate(to_out(master, occurrence_start=original), access)])
    return out


def find_conflicts(
    db: Session, user: User, start: datetime, end: datetime, exclude: set[str] | None = None
) -> list[EventOut]:
    """Timed, non-cancelled event instances that overlap [start, end)."""
    if end <= start:
        return []
    exclude = exclude or set()
    found = expand_range(db, user.id, start, end, invited=True)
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
def create_event(db: Session, user: User, data: EventCreate, token: str | None = None) -> EventOut:
    """`token`: the user's platform token, for creating the Meet Mind meeting as them."""
    event, calendar = _new_event(db, user, data)
    _set_rrule(event, data.rrule)
    db.add(event)
    db.flush()
    minutes = _reminders_for(db, user, calendar.user_id, data, new=True)
    sync_event_reminders(db, event, calendar.user_id, minutes, start_changed=True)
    error = _announce(db, user, token, event, None)
    db.commit()
    db.refresh(event)
    access = Access.owner if calendar.user_id == user.id else Access.edit
    return _event_out(db, user, event, access, meeting_error=error)


def update_event(
    db: Session, user: User, event_id: uuid.UUID, data: EventUpdate, token: str | None = None
) -> EventOut:
    """PUT on a row: a single event, a whole series ("all events"), or one edited occurrence."""
    event = event_repo.get_event(db, user.id, event_id, Access.edit)
    old_owner = event.calendar.user_id
    before = invitations.snapshot(event)
    old = (event.start_at, event.end_at, event.all_day, event.timezone, event.rrule)
    calendar = _apply_fields(db, user, event, data)
    if calendar.user_id != old_owner:
        _move_reminders(db, event, calendar.user_id)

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
    minutes = _reminders_for(db, user, calendar.user_id, data, new=False)
    sync_event_reminders(db, event, calendar.user_id, minutes, start_changed=start_changed)
    error = _announce(db, user, token, event, before)
    db.commit()
    db.refresh(event)
    access = Access.owner if calendar.user_id == user.id else Access.edit
    return _event_out(db, user, event, access, meeting_error=error)


def delete_event(db: Session, user: User, event_id: uuid.UUID, token: str | None = None) -> None:
    event = event_repo.get_event(db, user.id, event_id, Access.edit)
    invitations.removed(db, user, event, meetings.next_date(db, event) if event.rrule else None)
    meetings.drop_all(db, token, event)
    if event.recurring_event_id is not None:
        # Deleting an edited occurrence removes that occurrence from the series too.
        master = db.get(Event, event.recurring_event_id)
        if master is not None:
            master.exdates = [*master.exdates, event.original_start_at]
            db.delete(event)
            db.flush()
            _after_series_shrunk(db, master)
            db.commit()
            return
    db.delete(event)  # overrides of a master are removed by ON DELETE CASCADE
    db.commit()


# ---------------------------------------------------------------------------
# Mutations: single occurrences of a series
# ---------------------------------------------------------------------------
def _find_occurrence(db: Session, master: Event, key: str) -> tuple[datetime, Event | None]:
    """The occurrence's original start, and its own row if it was edited individually."""
    if master.rrule is None:
        raise AppError("This event is not a recurring series", code="not_recurring")
    original = rec.parse_occurrence_key(key)
    override = event_repo.get_override(db, master.id, original)
    if override is None and (original in set(master.exdates) or not rec.is_occurrence(master, original)):
        raise NotFoundError("Occurrence not found in this series", code="occurrence_not_found")
    return original, override


def _load_occurrence(db: Session, user: User, series_id: uuid.UUID, key: str) -> tuple[Event, datetime, Event | None]:
    master = event_repo.get_event(db, user.id, series_id, Access.edit)
    return (master, *_find_occurrence(db, master, key))


def _after_series_shrunk(db: Session, master: Event) -> None:
    """Drop a series with no remaining occurrences; otherwise refresh its bounds and reminders."""
    has_override = db.scalar(select(Event.id).where(Event.recurring_event_id == master.id).limit(1))
    if rec.first_start(master) is None and not has_override:
        db.delete(master)
        return
    master.recurrence_until = rec.series_until(master)
    sync_event_reminders(db, master, master.calendar.user_id, None, start_changed=True)


def _truncate_series(db: Session, master: Event, before: datetime) -> None:
    """End `master` just before the occurrence at `before`, dropping later exceptions."""
    master.rrule = rec.with_parts(master.rrule, COUNT=None, UNTIL=rec.until_before(before))
    master.exdates = [d for d in master.exdates if d < before]
    db.execute(delete(Event).where(Event.recurring_event_id == master.id, Event.original_start_at >= before))
    master.recurrence_until = rec.series_until(master)


def update_occurrence(
    db: Session, user: User, series_id: uuid.UUID, key: str, data: EventUpdate, scope: OccurrenceScope,
    token: str | None = None,
) -> EventOut:
    master, original, override = _load_occurrence(db, user, series_id, key)
    owner_id = master.calendar.user_id
    # Only the owner sets reminders; anyone else editing keeps the series' set.
    own_reminders = data.reminders if owner_id == user.id else None
    series_reminders = [r.minutes_before for r in master.reminders]

    if scope == OccurrenceScope.this:
        old_start = override.start_at if override is not None else None
        before = invitations.snapshot(override) if override is not None else invitations.snapshot(master, original)
        like = None
        if override is None:
            override, like = Event(recurring_event_id=master.id, original_start_at=original, exdates=[]), master
        # (queries: add to the session only once filled in)
        calendar = _apply_fields(db, user, override, data, like=like)
        db.add(override)
        db.flush()
        reminders = own_reminders if own_reminders is not None else series_reminders
        sync_event_reminders(db, override, calendar.user_id, reminders, start_changed=old_start != override.start_at)
        # The master's own rolling reminders must now skip this occurrence.
        sync_event_reminders(db, master, owner_id, None, start_changed=True)
        error = _announce(db, user, token, override, before)
        db.commit()
        db.refresh(override)
        access = Access.owner if calendar.user_id == user.id else Access.edit
        return _event_out(db, user, override, access, meeting_error=error)

    # scope == following
    first = rec.first_start(master)
    if first is not None and original <= first:
        return update_event(db, user, master.id, data, token)

    # Split: the old series ends before this occurrence; a new series starts here.
    old_rule, old_count = master.rrule, rec.rrule_parts(master.rrule).get("COUNT")
    before = rec.count_before(master, original)
    was = invitations.snapshot(master, original)
    _truncate_series(db, master, original)

    new_rule = data.rrule
    if new_rule and old_count and rec.normalize_rrule(new_rule, data.timezone, data.all_day) == old_rule:
        remaining = max(1, int(old_count) - before)
        new_rule = old_rule = rec.with_parts(old_rule, COUNT=str(remaining))
    new_series, calendar = _new_event(db, user, data, like=master)
    _set_rrule(new_series, new_rule)
    db.add(new_series)
    db.flush()
    reminders = own_reminders if own_reminders is not None else series_reminders
    sync_event_reminders(db, new_series, calendar.user_id, reminders, start_changed=True)
    meetings.prune(db, token, master)
    was.when = (*was.when[:3], old_rule)  # people are only told if the rule or the time really changed
    error = _announce(db, user, token, new_series, was)
    _after_series_shrunk(db, master)
    db.commit()
    db.refresh(new_series)
    access = Access.owner if calendar.user_id == user.id else Access.edit
    return _event_out(db, user, new_series, access, meeting_error=error)


def delete_occurrence(
    db: Session, user: User, series_id: uuid.UUID, key: str, scope: OccurrenceScope, token: str | None = None
) -> None:
    master, original, override = _load_occurrence(db, user, series_id, key)
    invitations.removed(db, user, override or master, None if override else original)
    if scope == OccurrenceScope.this:
        if override is not None:
            db.delete(override)
        master.exdates = [*master.exdates, original]
    else:
        first = rec.first_start(master)
        if first is not None and original <= first:
            meetings.drop_all(db, token, master)
            db.delete(master)
            db.commit()
            return
        _truncate_series(db, master, original)
    db.flush()
    meetings.prune(db, token, master)
    _after_series_shrunk(db, master)
    db.commit()


# ---------------------------------------------------------------------------
# Video meeting
# ---------------------------------------------------------------------------
def add_meeting(db: Session, user: User, event_id: uuid.UUID, key: str | None, token: str | None) -> EventOut:
    """Give an event, or one date of a series, a working Meet Mind meeting.

    Creates one when there is none, or when the last one has already been held, and tells invited people.
    """
    event = event_repo.get_event(db, user.id, event_id, Access.edit)
    original = None
    if event.rrule:
        if not key:
            raise AppError("This event repeats: say which date the meeting is for", code="occurrence_required")
        original, override = _find_occurrence(db, event, key)
        if override is not None:
            event, original = override, None
    before = invitations.snapshot(event, original)
    before.when = invitations.timing(event)
    event.video_meeting = True
    try:
        row, new = meetings.ensure(db, user, token, event, original, replace_if_over=True)
    except MeetMindError as exc:
        db.rollback()
        raise UnavailableError(str(exc), code="meet_mind_unavailable") from None
    if not before.video_meeting:
        invitations.process(db, user, event, before, meetings.link(row), original)
    elif new:
        invitations.link_ready(db, user, event, original, meetings.link(row))
    db.commit()
    return get_occurrence(db, user, event.id, key) if original else get_event(db, user, event.id)
