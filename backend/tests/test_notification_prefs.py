"""Advanced notification preferences: channels per type, quiet hours, task lead time, digests."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.models import Notification, Reminder, UserPreferences
from app.services import email as email_service
from app.services import notify
from app.services.digests import send_digests
from app.services.reminders import dispatch_due_reminders
from tests.test_events import iso, make_event


@pytest.fixture(autouse=True)
def email_on(monkeypatch):
    monkeypatch.setattr(notify.settings, "smtp_host", "smtp.test")


def _prefs(db, user) -> UserPreferences:
    return db.scalar(select(UserPreferences).where(UserPreferences.user_id == user.user["id"]))


def test_defaults_and_partial_channel_updates(user):
    p = user.get("/users/me/preferences").json()
    assert (p["work_start_minutes"], p["work_end_minutes"], p["work_days"]) == (540, 1020, [1, 2, 3, 4, 5])
    assert p["notification_channels"]["task_due"] == {"email": True, "browser": True}
    assert p["quiet_hours_enabled"] is False and p["daily_agenda_enabled"] is False

    r = user.put("/users/me/preferences", json={"notification_channels": {"task_due": {"email": False}}})
    assert r.status_code == 200, r.text
    ch = r.json()["notification_channels"]
    assert ch["task_due"] == {"email": False, "browser": True}
    r = user.put("/users/me/preferences", json={"notification_channels": {"task_due": {"browser": False}}})
    assert r.json()["notification_channels"]["task_due"] == {"email": False, "browser": False}

    r = user.put("/users/me/preferences", json={"work_start_minutes": 480, "work_end_minutes": 960,
                                                "work_days": [5, 1, 1, 2]})
    assert (r.json()["work_start_minutes"], r.json()["work_days"]) == (480, [1, 2, 5])


@pytest.mark.parametrize(
    "body",
    [
        {"notification_channels": {"bogus": {"email": True}}},
        {"work_days": [0]},
        {"quiet_start_minutes": 2000},
    ],
)
def test_invalid_preferences(user, body):
    assert user.put("/users/me/preferences", json=body).status_code == 422


def test_working_hours_must_end_after_start(user):
    r = user.put("/users/me/preferences", json={"work_start_minutes": 1000, "work_end_minutes": 900})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_working_hours"


def _quiet(start, end, tz="UTC", enabled=True):
    return SimpleNamespace(quiet_hours_enabled=enabled, quiet_start_minutes=start, quiet_end_minutes=end, timezone=tz)


def test_quiet_until():
    t = lambda h, m=0: datetime(2026, 12, 14, h, m, tzinfo=UTC)  # noqa: E731
    overnight = _quiet(22 * 60, 7 * 60)
    assert notify.quiet_until(overnight, t(23)) == datetime(2026, 12, 15, 7, tzinfo=UTC)
    assert notify.quiet_until(overnight, t(6, 59)) == t(7)
    assert notify.quiet_until(overnight, t(7)) is None
    assert notify.quiet_until(overnight, t(12)) is None
    lunch = _quiet(12 * 60, 13 * 60)
    assert notify.quiet_until(lunch, t(12, 30)) == t(13)
    assert notify.quiet_until(lunch, t(13, 30)) is None
    assert notify.quiet_until(_quiet(0, 0), t(1)) is None
    assert notify.quiet_until(_quiet(22 * 60, 7 * 60, enabled=False), t(23)) is None
    # Local time: 22:00-07:00 in Kolkata (UTC+5:30) ends at 01:30 UTC.
    kol = _quiet(22 * 60, 7 * 60, "Asia/Kolkata")
    assert notify.quiet_until(kol, t(20)) == datetime(2026, 12, 15, 1, 30, tzinfo=UTC)


def _fire(user, db, start_in=timedelta(hours=2)):
    start = (datetime.now(UTC) + start_in).replace(second=0, microsecond=0)
    make_event(user, start=start, title="Dentist", reminders=[30])
    queue: list = []
    now = start - timedelta(minutes=30)
    assert dispatch_due_reminders(db, now=now, email_queue=queue) == 1
    n = db.scalar(select(Notification).where(Notification.user_id == user.user["id"]))
    return queue, n, now


def test_email_held_during_quiet_hours_then_swept(user, db):
    p = _prefs(db, user)
    p.email_notifications = True
    p.quiet_hours_enabled = True
    p.quiet_start_minutes, p.quiet_end_minutes = 0, 1439  # quiet almost all day
    db.flush()
    queue, n, now = _fire(user, db)
    assert queue == []
    assert n.email_after is not None and n.email_after > now
    quiet_end = n.email_after
    assert email_service.claim_pending_emails(db, now=now) == []
    assert email_service.claim_pending_emails(db, now=quiet_end) == [n.id]
    # Claimed rows are leased: a second sweep doesn't queue them again...
    assert email_service.claim_pending_emails(db, now=quiet_end + timedelta(minutes=1)) == []
    # ...unless the send hasn't succeeded by the time the lease runs out.
    assert email_service.claim_pending_emails(db, now=quiet_end + notify.EMAIL_LEASE) == [n.id]


def test_email_switched_off_for_one_type(user, db):
    p = _prefs(db, user)
    p.email_notifications = True
    p.notification_channels = {"event_reminder": {"email": False}}
    db.flush()
    queue, n, _ = _fire(user, db)
    assert queue == [] and n.email_after is None


def test_sent_immediately_and_leased(user, db):
    _prefs(db, user).email_notifications = True
    db.flush()
    queue, n, now = _fire(user, db)
    assert queue == [n.id]
    assert n.email_after == now + notify.EMAIL_LEASE  # the sweep retries only if this send fails


def test_task_reminder_lead_time(user, db):
    user.put("/users/me/preferences", json={"task_reminder_minutes": 60})
    due = (datetime.now(UTC) + timedelta(hours=5)).replace(second=0, microsecond=0)
    task = user.post("/tasks", json={"title": "File taxes", "due_at": iso(due)}).json()
    r = db.scalar(select(Reminder).where(Reminder.task_id == task["id"]))
    assert r.remind_at == due - timedelta(hours=1) and r.minutes_before == 60
    assert dispatch_due_reminders(db, now=r.remind_at) == 1
    n = db.scalar(select(Notification).where(Notification.task_id == task["id"]))
    assert n.body.startswith("Due in 1 hour")


def test_daily_agenda_once_per_day(user, db):
    p = _prefs(db, user)
    p.daily_agenda_enabled, p.digest_minutes = True, 7 * 60
    db.flush()
    day = (datetime.now(UTC) + timedelta(days=3)).replace(hour=0, minute=0, second=0, microsecond=0)
    make_event(user, start=day.replace(hour=10), title="Design review", location="Room 2")
    user.post("/tasks", json={"title": "Ship it", "due_at": iso(day.replace(hour=15))})

    assert send_digests(db, now=day.replace(hour=6, minute=59)) == 0  # too early
    assert send_digests(db, now=day.replace(hour=7)) == 1
    assert send_digests(db, now=day.replace(hour=9)) == 0  # once a day
    n = db.scalar(select(Notification).where(Notification.user_id == user.user["id"]))
    assert n.type.value == "daily_agenda" and "1 event" in n.title
    assert "Design review · Room 2" in n.body and "Tasks due today: Ship it" in n.body
    assert send_digests(db, now=day.replace(hour=7) + timedelta(days=1)) == 1


def test_weekly_report_on_first_day_of_week(user, db):
    p = _prefs(db, user)
    p.weekly_report_enabled, p.week_start, p.digest_minutes = True, 1, 8 * 60
    db.flush()
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    monday = today + timedelta(days=(7 - today.weekday()) % 7 or 7, weeks=1)
    make_event(user, start=(monday - timedelta(days=3)).replace(hour=9), title="Retro")

    assert send_digests(db, now=(monday - timedelta(days=1)).replace(hour=9)) == 0  # Sunday
    assert send_digests(db, now=monday.replace(hour=9)) == 1
    n = db.scalar(select(Notification).where(Notification.user_id == user.user["id"]))
    assert n.type.value == "weekly_report"
    assert "Events: 1" in n.body and "Time booked: 1 h" in n.body
