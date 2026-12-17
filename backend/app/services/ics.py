"""iCalendar (RFC 5545) export and import.

Export writes one VEVENT per single event / series master (with RRULE + EXDATE) and one
per edited occurrence (same UID + RECURRENCE-ID), plus VALARMs, attendees and categories.

Import accepts files from other calendar apps: TZID (IANA or Windows names), UTC, floating
and date values; DTEND or DURATION; RRULE/EXDATE/RECURRENCE-ID; VALARM; ATTENDEE. Events
are matched on UID, so importing the same file again updates instead of duplicating.
"""
import hashlib
import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from icalendar import Alarm, Calendar as ICalendar, Event as IEvent, vCalAddress, vRecur, vText
from icalendar.timezone import tzid_from_dt
from icalendar.timezone.windows_to_olson import WINDOWS_TO_OLSON
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError
from app.models import Calendar, Event, EventAttendee, EventCategory, User
from app.models.enums import AttendeeStatus, EventStatus
from app.schemas.event import MAX_REMINDER_MINUTES, ImportResult, MeetingLink
from app.services import recurrence as rec
from app.services.reminders import sync_event_reminders
from app.services.time_utils import normalize_all_day, utcnow

log = logging.getLogger(__name__)

PRODID = "-//My Calendar//EN"
UID_DOMAIN = "mycalendar"
MAX_COMPONENTS = 5000
MAX_ERRORS = 50

_STATUS_OUT = {
    EventStatus.confirmed: "CONFIRMED",
    EventStatus.tentative: "TENTATIVE",
    EventStatus.cancelled: "CANCELLED",
}
_STATUS_IN = {v: k for k, v in _STATUS_OUT.items()}
_PARTSTAT_OUT = {
    AttendeeStatus.needs_action: "NEEDS-ACTION",
    AttendeeStatus.accepted: "ACCEPTED",
    AttendeeStatus.declined: "DECLINED",
    AttendeeStatus.tentative: "TENTATIVE",
}
_PARTSTAT_IN = {v: k for k, v in _PARTSTAT_OUT.items()}


class IcsError(AppError):
    code = "invalid_ics"


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------
def event_uid(event: Event) -> str:
    return event.ical_uid or f"{event.id}@{UID_DOMAIN}"


def _ical_time(event: Event, value: datetime) -> datetime | date:
    """Stored instant -> what goes into the file (a DATE, or a time in the event's zone)."""
    if event.all_day:
        return value.astimezone(UTC).date()
    return value.astimezone(ZoneInfo(event.timezone))


def _export_rrule(event: Event) -> vRecur:
    parts = rec.rrule_parts(event.rrule or "")
    if event.all_day and "UNTIL" in parts:
        # RFC 5545: UNTIL must be a DATE when DTSTART is a DATE.
        parts["UNTIL"] = parts["UNTIL"][:8]
    return vRecur.from_ical(";".join(f"{k}={v}" for k, v in parts.items()))


def _vevent(event: Event, uid: str, *, master: Event | None = None) -> IEvent:
    ve = IEvent()
    ve.add("uid", uid)
    ve.add("dtstamp", utcnow())
    ve.add("created", event.created_at)
    ve.add("last-modified", event.updated_at)
    ve.add("summary", event.title)
    if event.description:
        ve.add("description", event.description)
    if event.location:
        ve.add("location", event.location)
    ve.add("dtstart", _ical_time(event, event.start_at))
    end = event.end_at
    if event.all_day and end <= event.start_at:
        end = event.start_at + timedelta(days=1)
    ve.add("dtend", _ical_time(event, end))
    ve.add("status", _STATUS_OUT[event.status])
    if event.category is not None:
        ve.add("categories", [event.category.name])

    if master is not None:
        ve.add("recurrence-id", _ical_time(master, event.original_start_at))
    elif event.rrule:
        ve.add("rrule", _export_rrule(event))
        if event.exdates:
            ve.add("exdate", sorted(_ical_time(event, d) for d in event.exdates))

    for a in event.attendees:
        addr = vCalAddress(f"mailto:{a.email}")
        if a.name:
            addr.params["CN"] = vText(a.name)
        addr.params["PARTSTAT"] = vText(_PARTSTAT_OUT[a.response_status])
        ve.add("attendee", addr, encode=0)

    for r in event.reminders:
        alarm = Alarm()
        alarm.add("action", "DISPLAY")
        alarm.add("description", event.title)
        alarm.add("trigger", timedelta(minutes=-r.minutes_before))
        ve.add_component(alarm)
    return ve


def export_invitation(db: Session, event: Event, organizer: User, meeting: MeetingLink | None) -> bytes:
    """One event (or series) as a file an invited person can add to any calendar app."""
    master = db.get(Event, event.recurring_event_id) if event.recurring_event_id else None
    ve = _vevent(event, event_uid(master or event), master=master)
    ve.subcomponents.clear()  # reminders are the organizer's own
    ve.pop("categories", None)
    org = vCalAddress(f"mailto:{organizer.email}")
    org.params["CN"] = vText(organizer.full_name)
    ve.add("organizer", org, encode=0)
    if meeting is not None:
        ve.add("url", meeting.join_url)
        ve.pop("description", None)
        ve.add("description", "\n\n".join(filter(None, [f"Join with Meet Mind: {meeting.join_url}", event.description])))
    cal = ICalendar()
    cal.add("prodid", PRODID)
    cal.add("version", "2.0")
    cal.add("calscale", "GREGORIAN")
    cal.add_component(ve)
    cal.add_missing_timezones()
    return cal.to_ical()


def export_calendars(db: Session, calendars: list[Calendar], name: str) -> bytes:
    cal = ICalendar()
    cal.add("prodid", PRODID)
    cal.add("version", "2.0")
    cal.add("calscale", "GREGORIAN")
    cal.add("x-wr-calname", name)

    ids = [c.id for c in calendars]
    rows = list(
        db.scalars(
            select(Event).where(Event.calendar_id.in_(ids)).order_by(Event.start_at, Event.id)
        ).unique()
    )
    by_id = {e.id: e for e in rows}
    for e in rows:
        if e.recurring_event_id is None:
            cal.add_component(_vevent(e, event_uid(e)))
    for e in rows:
        if e.recurring_event_id is not None:
            master = by_id.get(e.recurring_event_id)
            if master is not None:
                cal.add_component(_vevent(e, event_uid(master), master=master))
    cal.add_missing_timezones()
    return cal.to_ical()


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------
def _zone_name(dt: datetime) -> str | None:
    """IANA name for an aware datetime's zone, if it can be determined."""
    tzid = tzid_from_dt(dt)
    for candidate in (tzid, WINDOWS_TO_OLSON.get(tzid or "")):
        if not candidate:
            continue
        if candidate in ("Z", "UTC", "Etc/UTC", "GMT"):
            return "UTC"
        try:
            ZoneInfo(candidate)
            return candidate
        except (ZoneInfoNotFoundError, ValueError):
            continue
    return None


def _to_utc(value: datetime | date, tz_name: str) -> datetime:
    """A DTSTART-like value -> stored UTC instant. Dates become floating UTC midnights."""
    if not isinstance(value, datetime):
        return datetime.combine(value, time.min, tzinfo=UTC)
    if value.tzinfo is None:
        return value.replace(tzinfo=ZoneInfo(tz_name)).astimezone(UTC)
    return value.astimezone(UTC)


@dataclass
class _Parsed:
    title: str
    description: str | None
    location: str | None
    start_at: datetime
    end_at: datetime
    all_day: bool
    timezone: str
    status: EventStatus
    reminders: list[int]
    attendees: list[tuple[str, str | None, AttendeeStatus]]
    category_name: str | None
    rrule: str | None = None
    exdates: list[datetime] = field(default_factory=list)


def _text(comp: IEvent, name: str, limit: int) -> str | None:
    v = comp.get(name)
    if v is None:
        return None
    s = str(v).strip()
    return s[:limit] or None


def _values(comp: IEvent, name: str) -> list:
    v = comp.get(name)
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _parse_component(comp: IEvent, default_tz: str, *, ignore_rrule: bool = False) -> _Parsed:
    dtstart = comp.get("dtstart")
    if dtstart is None:
        raise IcsError("missing DTSTART")
    start_raw = dtstart.dt
    all_day = not isinstance(start_raw, datetime)

    if all_day:
        tz_name = default_tz
    elif start_raw.tzinfo is None:
        tz_name = default_tz  # floating time: interpret in the importing user's zone
    else:
        tz_name = _zone_name(start_raw) or default_tz
    start = _to_utc(start_raw, tz_name)

    if comp.get("dtend") is not None:
        end = _to_utc(comp.get("dtend").dt, tz_name)
    elif comp.get("duration") is not None:
        end = start + comp.get("duration").dt
    else:
        end = start + timedelta(days=1) if all_day else start
    if all_day:
        start, end = normalize_all_day(start, end)
    elif end < start:
        end = start

    reminders: set[int] = set()
    for alarm in comp.walk("VALARM"):
        trig = alarm.get("trigger")
        if trig is None or not isinstance(trig.dt, timedelta):
            continue
        if str(trig.params.get("RELATED", "START")).upper() != "START":
            continue
        minutes = int(-trig.dt.total_seconds() // 60)
        if 0 <= minutes <= MAX_REMINDER_MINUTES:
            reminders.add(minutes)

    attendees: dict[str, tuple[str, str | None, AttendeeStatus]] = {}
    for a in _values(comp, "attendee")[:100]:
        email = str(a).strip()
        if email.lower().startswith("mailto:"):
            email = email[7:]
        email = email.strip().lower()
        if "@" not in email or len(email) > 320 or email in attendees:
            continue
        params = getattr(a, "params", {})
        cn = str(params.get("CN", "")).strip()[:120] or None
        partstat = _PARTSTAT_IN.get(str(params.get("PARTSTAT", "")).upper(), AttendeeStatus.needs_action)
        attendees[email] = (email, cn, partstat)

    category = None
    for c in _values(comp, "categories"):
        cats = getattr(c, "cats", None) or []
        if cats:
            category = str(cats[0]).strip() or None
            break

    status = _STATUS_IN.get(str(comp.get("status", "")).upper(), EventStatus.confirmed)

    rrule = None
    raw_rule = comp.get("rrule")
    if isinstance(raw_rule, list):
        raw_rule = raw_rule[0] if raw_rule else None
    if raw_rule is not None and not ignore_rrule:
        rrule = rec.normalize_rrule(raw_rule.to_ical().decode(), tz_name, all_day)

    exdates: list[datetime] = []
    for ex in _values(comp, "exdate"):
        for d in getattr(ex, "dts", []):
            exdates.append(_to_utc(d.dt, tz_name))

    return _Parsed(
        title=_text(comp, "summary", 200) or "(No title)",
        description=_text(comp, "description", 10000),
        location=_text(comp, "location", 255),
        start_at=start,
        end_at=end,
        all_day=all_day,
        timezone=tz_name,
        status=status,
        reminders=sorted(reminders)[:5],
        attendees=list(attendees.values()),
        category_name=category,
        rrule=rrule,
        exdates=sorted(set(exdates)),
    )


def _apply(event: Event, p: _Parsed, calendar: Calendar, categories: dict[str, EventCategory]) -> None:
    event.calendar_id = calendar.id
    cat = categories.get((p.category_name or "").lower())
    event.category_id = cat.id if cat else None
    event.title = p.title
    event.description = p.description
    event.location = p.location
    event.start_at = p.start_at
    event.end_at = p.end_at
    event.all_day = p.all_day
    event.timezone = p.timezone
    event.status = p.status
    invited = {a.email: (a.response_status, a.invited_at, a.invited_via) for a in event.attendees if a.invited}
    event.attendees.clear()
    for email, name, status in p.attendees:
        answer, at, via = invited.get(email, (status, None, None))
        event.attendees.append(
            EventAttendee(email=email, name=name, response_status=answer, invited_at=at, invited_via=via)
        )


def _fallback_uid(comp: IEvent) -> str:
    """Stable UID for components that lack one, so re-imports still match."""
    key = "|".join(str(comp.get(k, "")) for k in ("summary", "dtstart", "dtend", "location"))
    if comp.get("dtstart") is not None:
        key += "|" + comp.get("dtstart").to_ical().decode()
    return f"nouid-{hashlib.sha1(key.encode()).hexdigest()}"


def parse_ics(content: bytes) -> list[IEvent]:
    try:
        cal = ICalendar.from_ical(content)
    except (ValueError, IndexError, KeyError) as e:
        raise IcsError(f"Not a valid iCalendar file: {e}") from None
    if isinstance(cal, list):  # several VCALENDARs concatenated
        comps = [c for one in cal for c in one.walk("VEVENT")]
    else:
        comps = list(cal.walk("VEVENT"))
    if len(comps) > MAX_COMPONENTS:
        raise IcsError(f"Too many events in one file (max {MAX_COMPONENTS})")
    return comps


def import_ics(db: Session, user: User, calendar: Calendar, content: bytes) -> ImportResult:
    if len(content) > settings.ics_max_bytes:
        raise IcsError(f"File too large (max {settings.ics_max_bytes // (1024 * 1024)} MB)")
    comps = parse_ics(content)
    default_tz = user.preferences.timezone if user.preferences else "UTC"
    categories = {
        c.name.lower(): c for c in db.scalars(select(EventCategory).where(EventCategory.user_id == user.id))
    }

    # Group by UID: the series/single component plus any RECURRENCE-ID overrides.
    groups: dict[str, dict] = {}
    for comp in comps:
        uid = str(comp.get("uid") or "").strip()[:255] or _fallback_uid(comp)
        g = groups.setdefault(uid, {"main": None, "overrides": []})
        if comp.get("recurrence-id") is not None:
            g["overrides"].append(comp)
        elif g["main"] is None:
            g["main"] = comp

    result = ImportResult(created=0, updated=0, skipped=0, errors=[])

    def fail(uid: str, msg: str) -> None:
        result.skipped += 1
        if len(result.errors) < MAX_ERRORS:
            result.errors.append(f"{uid}: {msg}")

    for uid, g in groups.items():
        main, overrides = g["main"], g["overrides"]
        if main is None:
            # Overrides whose series isn't in the file: keep them as standalone events.
            for comp in overrides:
                rid = comp.get("recurrence-id").to_ical().decode()
                _import_one(db, user, calendar, categories, f"{uid}#{rid}"[:255], comp, [], result, fail)
            continue
        _import_one(db, user, calendar, categories, uid, main, overrides, result, fail)

    db.commit()
    return result


def _import_one(db, user, calendar, categories, uid, main, overrides, result, fail) -> None:
    default_tz = user.preferences.timezone if user.preferences else "UTC"
    savepoint = db.begin_nested()
    try:
        try:
            p = _parse_component(main, default_tz)
        except rec.RecurrenceError as e:
            # Unsupported recurrence: keep the first occurrence rather than dropping the event.
            p = _parse_component(main, default_tz, ignore_rrule=True)
            if len(result.errors) < MAX_ERRORS:
                result.errors.append(f"{uid}: {e.message}; imported the first occurrence only")
            overrides = []

        event = db.scalar(
            select(Event).where(
                Event.calendar_id == calendar.id, Event.ical_uid == uid, Event.recurring_event_id.is_(None)
            )
        )
        is_new = event is None
        if is_new:
            event = Event(ical_uid=uid, exdates=[])
        else:
            db.execute(delete(Event).where(Event.recurring_event_id == event.id))
        _apply(event, p, calendar, categories)
        db.add(event)
        event.rrule = p.rrule
        event.exdates = p.exdates if p.rrule else []
        if p.rrule and rec.first_start(event) is None:
            raise rec.RecurrenceError("the recurrence rule produces no occurrences")
        event.recurrence_until = rec.series_until(event) if p.rrule else None
        db.flush()

        override_rows: list[tuple[Event, list[int]]] = []
        if p.rrule:
            for comp in overrides:
                original = _to_utc(comp.get("recurrence-id").dt, event.timezone)
                if event.all_day:
                    original = datetime.combine(original.date(), time.min, tzinfo=UTC)
                if not rec.is_occurrence(event, original) or original in event.exdates:
                    continue
                op = _parse_component(comp, event.timezone)
                if op.status == EventStatus.cancelled:
                    event.exdates = sorted({*event.exdates, original})
                    continue
                ov = Event(recurring_event_id=event.id, original_start_at=original, exdates=[])
                _apply(ov, op, calendar, categories)
                db.add(ov)
                override_rows.append((ov, op.reminders))
        db.flush()
        for ov, minutes in override_rows:
            sync_event_reminders(db, ov, user.id, minutes, start_changed=True)
        sync_event_reminders(db, event, user.id, p.reminders, start_changed=True)
        db.flush()
        savepoint.commit()
        if is_new:
            result.created += 1
        else:
            result.updated += 1
    except (AppError, ValueError, TypeError, KeyError, AttributeError) as e:
        savepoint.rollback()
        msg = e.message if isinstance(e, AppError) else str(e) or e.__class__.__name__
        log.info("ICS import skipped %s: %s", uid, msg)
        fail(uid, msg)


def export_filename(name: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in "-_ " else "_" for ch in name).strip() or "calendar"
    return f"{safe}.ics"

