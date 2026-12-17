"""Telling attendees about an event, and their answers.

Saving an event invites the people who were just added to it, and keeps those already invited
informed when it moves, is cancelled, or they are removed. People with a My Calendar account get a
notification and see the event in their own calendar; others get an e-mail when e-mail is set up.
Attendees that were only noted down before (old events, .ics imports) are left alone, unless the
event is given a video meeting: then everyone on it is invited.
"""
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import event as sa_event
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import NotFoundError
from app.models import Event, EventAttendee, Notification, User
from app.models.enums import AttendeeStatus, EventStatus, NotificationType, TimeFormat
from app.repositories import events as event_repo
from app.repositories.calendars import Access
from app.schemas.event import MeetingLink
from app.services import ics, meetings
from app.services.notify import queue_email
from app.services.time_utils import utcnow

log = logging.getLogger(__name__)

ANSWER_TEXT = {
    AttendeeStatus.accepted: "accepted",
    AttendeeStatus.declined: "declined",
    AttendeeStatus.tentative: "might join",
}


@dataclass
class Before:
    """An event's invitation-relevant state before it was changed."""

    emails: set[str] = field(default_factory=set)
    invited: set[str] = field(default_factory=set)
    when: tuple = ()
    location: str | None = None
    cancelled: bool = False
    video_meeting: bool = False


def timing(event: Event) -> tuple:
    return event.start_at, event.end_at, event.all_day, event.rrule


def snapshot(event: Event, occurrence: datetime | None = None) -> Before:
    """`occurrence`: the state of that one date of a series."""
    when = timing(event)
    if occurrence is not None:
        when = (occurrence, occurrence + (event.end_at - event.start_at), event.all_day, None)
    return Before(
        emails={a.email for a in event.attendees},
        invited={a.email for a in event.attendees if a.invited},
        when=when,
        location=event.location,
        cancelled=event.status == EventStatus.cancelled,
        video_meeting=event.video_meeting,
    )


def describe_when(event: Event, start: datetime, tz: str, tf: TimeFormat) -> str:
    end = start + (event.end_at - event.start_at)
    if event.all_day:
        last = (end - timedelta(days=1)).date()
        text = start.strftime("%a %d %b %Y")
        if last > start.date():
            text += " – " + last.strftime("%a %d %b %Y")
        text += ", all day"
    else:
        zone = ZoneInfo(tz)
        s, e = start.astimezone(zone), end.astimezone(zone)

        def clock(d: datetime) -> str:
            return d.strftime("%H:%M") if tf == TimeFormat.h24 else d.strftime("%I:%M %p").lstrip("0")

        until = clock(e) if s.date() == e.date() else f"{e.strftime('%a %d %b')}, {clock(e)}"
        text = f"{s.strftime('%a %d %b %Y')}, {clock(s)} – {until}"
    return text + (" (repeats)" if event.rrule else "")


def _when_for(user: User, event: Event, start: datetime) -> str:
    p = user.preferences
    return describe_when(event, start, p.timezone if p else event.timezone, p.time_format if p else TimeFormat.h12)


def _account(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email, User.is_active.is_(True)))


def _is_over(event: Event) -> bool:
    end = event.recurrence_until if event.rrule else event.end_at
    return end is not None and end <= utcnow()


def _notify(db: Session, user: User, title: str, body: str, event: Event | None, occurrence: datetime | None) -> None:
    n = Notification(
        user_id=user.id, type=NotificationType.event_invitation, title=title[:255], body=body,
        event_id=event.id if event is not None else None, occurrence_start_at=occurrence,
    )
    db.add(n)
    db.flush()
    queue_email(db, n)


def _email(
    db: Session, to: str, subject: str, intro: str, event: Event, start: datetime, organizer: User,
    meeting: MeetingLink | None = None, *, attach: bool = False,
) -> None:
    """Queue an e-mail for the worker, once the event is really saved."""
    lines = [intro, "", event.title, f"{describe_when(event, start, event.timezone, TimeFormat.h12)} ({event.timezone})"]
    if meeting:
        lines += [f"Join with Meet Mind: {meeting.join_url}", "(you need to sign in with an Instaviv account)"]
    if event.location:
        lines.append(f"Where: {event.location}")
    if event.description and attach:
        lines += ["", event.description]
    lines += ["", f"Questions? Reply to this e-mail to reach {organizer.full_name}."]
    job = {
        "to": to, "subject": subject[:200], "text": "\n".join(lines), "reply_to": organizer.email,
        "invite_ics": ics.export_invitation(db, event, organizer, meeting).decode() if attach else None,
    }

    def send(_session) -> None:
        from app.workers.tasks import send_invitation_email  # the worker module imports services

        try:
            send_invitation_email.delay(**job)
        except Exception:  # the event is saved; a broker outage must not turn that into an error
            log.exception("Could not queue an invitation e-mail")

    sa_event.listen(db, "after_commit", send, once=True)


def process(
    db: Session, actor: User, event: Event, before: Before | None, meeting: MeetingLink | None,
    occurrence: datetime | None = None,
) -> None:
    """Invite and inform after `event` was saved (`before` is None for a new event).

    `occurrence`: the next date of a series, which the messages talk about.
    """
    old = before or Before()
    owner = db.get(User, event.calendar.user_id)
    cancelled = event.status == EventStatus.cancelled
    moved = before is not None and old.when != timing(event)
    start = occurrence or event.start_at
    people = {a.email: a for a in event.attendees}

    if moved:
        for a in people.values():
            if a.invited:
                a.response_status = AttendeeStatus.needs_action  # they agreed to another time
    if _is_over(event):
        return

    def tell(email: str, title: str, intro: str, *, on_event: bool = True, details: bool = True) -> str | None:
        """Returns how the person was told: "app", "email", or None when there is no way to."""
        user = _account(db, email)
        if user is not None:
            if user.id != actor.id:
                body = _when_for(user, event, start)
                if details and meeting:
                    body += f"\nMeet Mind: {meeting.join_url}"
                if details and event.location:
                    body += f"\n{event.location}"
                _notify(db, user, title, body, event if on_event else None, occurrence if on_event else None)
            return "app"
        if not settings.email_enabled:
            return None
        _email(db, email, title, intro, event, start, owner, meeting if details else None, attach=details)
        return "email"

    invite_all = event.video_meeting and not old.video_meeting
    changed = moved or old.location != event.location or old.cancelled or invite_all
    for email, a in people.items():
        if email == owner.email:
            continue  # it's on their calendar already
        if a.invited:
            if cancelled and not old.cancelled:
                tell(email, f"Cancelled: {event.title}", f"{actor.full_name} cancelled this event.", details=False)
            elif changed and not cancelled:
                tell(email, f"Updated: {event.title}", f"{actor.full_name} updated this event.")
        elif not cancelled and (email not in old.emails or invite_all):
            via = tell(
                email, f"{actor.full_name} invited you: {event.title}", f"{actor.full_name} invited you to this event."
            )
            # Someone without an account finds the event waiting when they first sign in. That is only safe
            # where the platform vouches for e-mail addresses: elsewhere anyone could register with theirs.
            if via is not None or settings.platform_login:
                a.invited_at, a.invited_via = utcnow(), via
    for email in old.invited - people.keys() - {owner.email}:
        if not old.cancelled:
            tell(email, f"You're no longer invited: {event.title}", f"{actor.full_name} removed you from this event.",
                 on_event=False, details=False)
    db.flush()


def removed(db: Session, actor: User, event: Event, occurrence: datetime | None = None) -> None:
    """The event (or one date of it) is being deleted."""
    start = occurrence or event.start_at
    over = start + (event.end_at - event.start_at) <= utcnow() if occurrence else _is_over(event)
    if over or event.status == EventStatus.cancelled:
        return
    owner = db.get(User, event.calendar.user_id)
    title = f"Cancelled: {event.title}"
    for a in event.attendees:
        if not a.invited or a.email == owner.email:
            continue
        user = _account(db, a.email)
        if user is not None:
            if user.id != actor.id:
                _notify(db, user, title, _when_for(user, event, start), None, None)
        elif a.invited_via == "email" and settings.email_enabled:
            _email(db, a.email, title, f"{actor.full_name} cancelled this event.", event, start, owner)


def link_ready(db: Session, actor: User, event: Event, occurrence: datetime | None, meeting: MeetingLink) -> None:
    """A meeting was created (or replaced) on its own, after the invitations went out."""
    for a in event.attendees:
        user = _account(db, a.email) if a.invited and a.response_status != AttendeeStatus.declined else None
        if user is not None and user.id not in (actor.id, event.calendar.user_id):
            body = f"{_when_for(user, event, occurrence or event.start_at)}\nMeet Mind: {meeting.join_url}"
            _notify(db, user, f"Meeting link ready: {event.title}", body, event, occurrence)


def claim(db: Session, user: User) -> None:
    """A platform user was just created: tell them about the events already waiting for them."""
    waiting = db.scalars(
        select(EventAttendee).where(EventAttendee.email == user.email, EventAttendee.invited_at.is_not(None))
    ).all()
    for a in waiting:
        event = db.get(Event, a.event_id)
        a.invited_via = "app"
        if event.status == EventStatus.cancelled or _is_over(event):
            continue
        occurrence = meetings.next_date(db, event) if event.rrule else None
        owner = db.get(User, event.calendar.user_id)
        _notify(db, user, f"{owner.full_name} invited you: {event.title}",
                _when_for(user, event, occurrence or event.start_at), event, occurrence)


def respond(db: Session, user: User, event_id: uuid.UUID, status: AttendeeStatus) -> None:
    """The user answers their invitation (for every date, when the event repeats)."""
    event = event_repo.get_event(db, user.id, event_id, Access.free_busy)
    mine = next((a for a in event.attendees if a.invited and a.email == user.email), None)
    if mine is None:
        raise NotFoundError("You aren't invited to this event", code="not_invited")
    if mine.response_status == status:
        return
    mine.response_status = status
    owner = db.get(User, event.calendar.user_id)
    if not _is_over(event):
        _notify(db, owner, f"{user.full_name} {ANSWER_TEXT[status]}: {event.title}",
                _when_for(owner, event, event.start_at), event, None)
    db.commit()
