"""Notification preferences: which channels a notification goes out on, and when.

Every notification is kept in-app. On top of that it may be e-mailed (when e-mail is set up
on the server, the user turned e-mail on, and the per-type e-mail switch is on) and shown as a
browser pop-up (decided in the browser from the same preferences). During quiet hours e-mails
wait until the quiet period ends; the browser skips pop-ups.
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Notification, User, UserPreferences
from app.models.enums import NotificationType
from app.services.time_utils import utcnow

# Defaults for types the user hasn't configured.
DEFAULT_CHANNELS: dict[str, dict[str, bool]] = {
    NotificationType.event_reminder.value: {"email": True, "browser": True},
    NotificationType.task_due.value: {"email": True, "browser": True},
    NotificationType.calendar_shared.value: {"email": True, "browser": True},
    NotificationType.event_invitation.value: {"email": True, "browser": True},
    NotificationType.daily_agenda.value: {"email": True, "browser": False},
    NotificationType.weekly_report.value: {"email": True, "browser": False},
    NotificationType.system.value: {"email": False, "browser": True},
}
CONFIGURABLE_TYPES = (
    NotificationType.event_reminder.value,
    NotificationType.task_due.value,
    NotificationType.calendar_shared.value,
    NotificationType.event_invitation.value,
)
# A queued e-mail is "leased" for this long; if it still isn't sent the sweep re-queues it.
EMAIL_LEASE = timedelta(minutes=10)
# Give up on e-mails not sent this long after the notification (quiet hours hold at most a day).
EMAIL_GIVE_UP = timedelta(days=2)


def merge_channels(stored: dict | None) -> dict[str, dict[str, bool]]:
    """Effective per-type channel switches: stored values over the defaults."""
    stored = stored or {}
    out = {}
    for t, default in DEFAULT_CHANNELS.items():
        mine = stored.get(t) or {}
        out[t] = {k: bool(mine.get(k, v)) for k, v in default.items()}
    return out


def channels(prefs: UserPreferences | None) -> dict[str, dict[str, bool]]:
    return merge_channels(prefs.notification_channels if prefs else None)


def email_wanted(prefs: UserPreferences | None, ntype: NotificationType | str) -> bool:
    if not settings.email_enabled or prefs is None or not prefs.email_notifications:
        return False
    key = ntype.value if isinstance(ntype, NotificationType) else ntype
    return channels(prefs).get(key, {}).get("email", False)


def _at(day, minutes: int, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, time(minutes // 60 % 24, minutes % 60), tzinfo=tz)


def quiet_until(prefs: UserPreferences | None, now: datetime) -> datetime | None:
    """If `now` falls in the user's quiet hours, the instant they end; otherwise None."""
    if prefs is None or not prefs.quiet_hours_enabled:
        return None
    start, end = prefs.quiet_start_minutes, prefs.quiet_end_minutes
    if start == end:
        return None
    tz = ZoneInfo(prefs.timezone)
    local = now.astimezone(tz)
    m = local.hour * 60 + local.minute
    today = local.date()
    if start < end:  # e.g. 13:00-14:00
        return _at(today, end, tz) if start <= m < end else None
    # Overnight, e.g. 22:00-07:00
    if m >= start:
        return _at(today + timedelta(days=1), end, tz)
    if m < end:
        return _at(today, end, tz)
    return None


def queue_email(db: Session, n: Notification, now: datetime | None = None, *, sending_now: bool = False) -> bool:
    """Mark `n` for e-mailing if the user wants it.

    The periodic sweep sends every notification whose `email_after` has passed. A caller
    that enqueues the e-mail itself passes sending_now=True: it gets True back when it may
    send right away, and the sweep only steps in if that send hasn't succeeded within the
    lease. During quiet hours the e-mail is held until they end.
    """
    now = now or utcnow()
    user = db.get(User, n.user_id)
    prefs = user.preferences if user else None
    if user is None or not user.is_active or not email_wanted(prefs, n.type):
        return False
    held = quiet_until(prefs, now)
    if held is not None:
        n.email_after = held
        return False
    if not sending_now:
        n.email_after = now
        return False
    n.email_after = now + EMAIL_LEASE
    return True
