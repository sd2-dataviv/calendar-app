"""Rolling reminders for recurring series, and e-mail notifications."""
from datetime import UTC, datetime, timedelta
from unittest import mock

import pytest
from sqlalchemy import select

from app.models import Notification, Reminder, UserPreferences
from app.services import email as email_service
from app.services.reminders import dispatch_due_reminders
from tests.test_events import iso
from tests.test_recurrence import body_from, key, series


def _day_start():
    now = datetime.now(UTC)
    return datetime(now.year, now.month, now.day, 9, tzinfo=UTC) + timedelta(days=2)


def test_series_reminder_rolls_to_next_occurrence(user, db):
    start = _day_start()
    ev = series(user, start, "FREQ=DAILY;COUNT=3", reminders=[15])
    rem = ev["reminders"][0]
    assert rem["remind_at"] == iso(start - timedelta(minutes=15))

    first_fire = start - timedelta(minutes=15)
    assert dispatch_due_reminders(db, now=first_fire) == 1
    assert dispatch_due_reminders(db, now=first_fire + timedelta(minutes=1)) == 0

    r = db.scalar(select(Reminder).where(Reminder.id == rem["id"]))
    assert r.sent_at is None  # re-armed
    assert r.occurrence_start_at == start + timedelta(days=1)
    assert r.remind_at == start + timedelta(days=1) - timedelta(minutes=15)

    assert dispatch_due_reminders(db, now=r.remind_at) == 1
    assert dispatch_due_reminders(db, now=start + timedelta(days=2, minutes=-15)) == 1
    db.refresh(r)
    assert r.sent_at is not None  # series finished: retired
    notes = db.scalars(select(Notification).order_by(Notification.occurrence_start_at)).all()
    assert [n.occurrence_start_at for n in notes] == [start + timedelta(days=i) for i in range(3)]


def test_series_reminder_skips_deleted_and_edited_occurrences(user, db):
    start = _day_start()
    ev = series(user, start, "FREQ=DAILY;COUNT=4", reminders=[10])
    user.delete(f"/events/{ev['id']}/occurrences/{key(start)}")
    second = start + timedelta(days=1)
    moved = second + timedelta(hours=5)
    ov = user.put(
        f"/events/{ev['id']}/occurrences/{key(second)}", params={"scope": "this"},
        json=body_from(ev, title="Moved", start_at=iso(moved), end_at=iso(moved + timedelta(hours=1)), rrule=None),
    ).json()
    # The edited occurrence has its own reminder at its new time.
    assert [x["remind_at"] for x in ov["reminders"]] == [iso(moved - timedelta(minutes=10))]

    master_rem = db.scalar(select(Reminder).where(Reminder.event_id == ev["id"]))
    assert master_rem.occurrence_start_at == start + timedelta(days=2)

    assert dispatch_due_reminders(db, now=second - timedelta(minutes=10)) == 0
    assert dispatch_due_reminders(db, now=moved - timedelta(minutes=10)) == 1
    titles = [n.title for n in db.scalars(select(Notification))]
    assert titles == ["Moved"]


def test_all_day_series_reminder_uses_local_midnight(make_user, db):
    user = make_user(timezone="Asia/Kolkata")
    day = _day_start().replace(hour=0)
    ev = series(user, day, "FREQ=WEEKLY;COUNT=2", hours=24, all_day=True, timezone="Asia/Kolkata", reminders=[60])
    # Midnight IST is 18:30 UTC the previous day; one hour earlier is 17:30.
    expected = day - timedelta(hours=6, minutes=30)
    assert ev["reminders"][0]["remind_at"] == iso(expected)


# ---------------------------------------------------------------------------
# E-mail
# ---------------------------------------------------------------------------
def test_preferences_and_meta(user):
    assert user.get("/users/me/preferences").json()["email_notifications"] is False
    r = user.put("/users/me/preferences", json={"email_notifications": True})
    assert r.status_code == 200 and r.json()["email_notifications"] is True
    assert "email_enabled" in user.client.get("/api/v1/meta").json()


@pytest.fixture
def smtp(monkeypatch):
    monkeypatch.setattr(email_service.settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(email_service.settings, "smtp_port", 2525)
    monkeypatch.setattr(email_service.settings, "smtp_user", "")
    monkeypatch.setattr(email_service.settings, "smtp_ssl", False)
    monkeypatch.setattr(email_service.settings, "smtp_starttls", False)
    with mock.patch.object(email_service.smtplib, "SMTP") as cls:
        yield cls.return_value  # SMTP.__enter__ returns the connection itself


def _due_notification(user, db, *, opted_in: bool) -> list:
    prefs = db.scalar(select(UserPreferences).where(UserPreferences.user_id == user.user["id"]))
    prefs.email_notifications = opted_in
    db.flush()
    start = datetime.now(UTC) + timedelta(hours=2)
    user.post("/events", json={"title": "Dentist", "start_at": iso(start), "end_at": iso(start + timedelta(hours=1)),
                               "reminders": [30], "location": "Main St"})
    queue: list = []
    assert dispatch_due_reminders(db, now=start - timedelta(minutes=30), email_queue=queue) == 1
    return queue


def test_dispatch_queues_email_only_for_opted_in_users(user, make_user, db):
    assert _due_notification(user, db, opted_in=False) == []
    other = make_user()
    assert len(_due_notification(other, db, opted_in=True)) == 1


def test_send_notification_email_once(user, db, smtp):
    (nid,) = _due_notification(user, db, opted_in=True)
    assert email_service.send_notification_email(db, nid) is True
    msg = smtp.send_message.call_args.args[0]
    assert msg["To"] == user.user["email"]
    assert msg["Subject"] == "Reminder: Dentist"
    assert "Main St" in msg.get_body(("plain",)).get_content()
    assert "<strong>Dentist</strong>" in msg.get_body(("html",)).get_content()
    assert db.get(Notification, nid).emailed_at is not None
    # Idempotent: a retried task does not send twice.
    assert email_service.send_notification_email(db, nid) is False
    assert smtp.send_message.call_count == 1


def test_no_email_when_user_opted_out_later(user, db, smtp):
    (nid,) = _due_notification(user, db, opted_in=True)
    user.put("/users/me/preferences", json={"email_notifications": False})
    assert email_service.send_notification_email(db, nid) is False
    smtp.send_message.assert_not_called()


def test_smtp_failure_raises_for_retry(user, db, smtp):
    (nid,) = _due_notification(user, db, opted_in=True)
    smtp.send_message.side_effect = email_service.smtplib.SMTPServerDisconnected("down")
    with pytest.raises(OSError):
        email_service.send_notification_email(db, nid)
    assert db.get(Notification, nid).emailed_at is None


def test_html_is_escaped(user, db, smtp):
    start = datetime.now(UTC) + timedelta(hours=2)
    prefs = db.scalar(select(UserPreferences).where(UserPreferences.user_id == user.user["id"]))
    prefs.email_notifications = True
    db.flush()
    user.post("/events", json={"title": "<script>x</script>", "start_at": iso(start),
                               "end_at": iso(start + timedelta(hours=1)), "reminders": [5]})
    queue: list = []
    dispatch_due_reminders(db, now=start - timedelta(minutes=5), email_queue=queue)
    email_service.send_notification_email(db, queue[0])
    html = smtp.send_message.call_args.args[0].get_body(("html",)).get_content()
    assert "<script>" not in html and "&lt;script&gt;" in html
