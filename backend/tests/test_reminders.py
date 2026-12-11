from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models import Notification, Reminder
from app.services.reminders import dispatch_due_reminders
from tests.test_events import iso


def _create(user, start, **kw):
    body = {"title": "Sync", "start_at": iso(start), "end_at": iso(start + timedelta(hours=1)), **kw}
    r = user.post("/events", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_dispatch_creates_notification_once(user, db):
    start = datetime.now(UTC) + timedelta(hours=2)
    ev = _create(user, start, reminders=[30], location="HQ")
    remind_at = start - timedelta(minutes=30)

    assert dispatch_due_reminders(db, now=remind_at - timedelta(seconds=1)) == 0
    assert dispatch_due_reminders(db, now=remind_at) == 1
    assert dispatch_due_reminders(db, now=remind_at + timedelta(minutes=1)) == 0  # idempotent

    notes = user.get("/notifications").json()
    assert notes["total"] == 1
    n = notes["items"][0]
    assert n["type"] == "event_reminder" and n["event_id"] == ev["id"]
    assert n["title"] == "Sync" and "in 30 minutes" in n["body"] and "HQ" in n["body"]
    assert user.get("/notifications/unread-count").json() == {"count": 1}
    assert user.post(f"/notifications/{n['id']}/read").json()["read_at"] is not None
    assert user.get("/notifications", params={"unread": True}).json()["total"] == 0


def test_moving_event_reschedules_unsent_reminders(user, db):
    start = datetime.now(UTC) + timedelta(hours=3)
    ev = _create(user, start, reminders=[10])
    new_start = start + timedelta(days=1)
    r = user.put(
        f"/events/{ev['id']}",
        json={"title": "Sync", "start_at": iso(new_start), "end_at": iso(new_start + timedelta(hours=1))},
    )
    reminders = r.json()["reminders"]
    assert [x["minutes_before"] for x in reminders] == [10]  # omitted => kept
    assert reminders[0]["remind_at"] == iso(new_start - timedelta(minutes=10))
    # Nothing fires at the old time.
    assert dispatch_due_reminders(db, now=start - timedelta(minutes=10)) == 0


def test_changing_only_reminders_keeps_sent_state(user, db):
    start = datetime.now(UTC) + timedelta(hours=3)
    ev = _create(user, start, reminders=[60])
    dispatch_due_reminders(db, now=start - timedelta(minutes=60))
    body = {"title": "Sync", "start_at": iso(start), "end_at": iso(start + timedelta(hours=1)), "reminders": [60, 5]}
    rem = user.put(f"/events/{ev['id']}", json=body).json()["reminders"]
    by_min = {x["minutes_before"]: x for x in rem}
    assert by_min[60]["sent_at"] is not None
    assert by_min[5]["sent_at"] is None


def test_past_lead_time_fires_immediately_and_past_events_never(user, db):
    soon = datetime.now(UTC) + timedelta(minutes=3)
    ev = _create(user, soon, reminders=[10])
    assert ev["reminders"][0]["sent_at"] is None
    assert dispatch_due_reminders(db, now=datetime.now(UTC) + timedelta(seconds=1)) == 1

    past = datetime.now(UTC) - timedelta(hours=1)
    ev2 = _create(user, past, reminders=[10])
    assert ev2["reminders"][0]["sent_at"] is not None


def test_cancelled_event_reminder_is_skipped(user, db):
    start = datetime.now(UTC) + timedelta(hours=1)
    _create(user, start, reminders=[15], status="cancelled")
    assert dispatch_due_reminders(db, now=start) == 0
    assert db.scalar(select(Reminder).where(Reminder.sent_at.is_(None))) is None


def test_task_due_reminder(user, db):
    due = datetime.now(UTC) + timedelta(hours=1)
    t = user.post("/tasks", json={"title": "File taxes", "due_at": iso(due)}).json()
    assert dispatch_due_reminders(db, now=due) == 1
    n = db.scalar(select(Notification).where(Notification.task_id == t["id"]))
    assert n.title == "Task due: File taxes"

    # Completing a task removes its pending reminder.
    due2 = datetime.now(UTC) + timedelta(hours=2)
    t2 = user.post("/tasks", json={"title": "Call", "due_at": iso(due2)}).json()
    user.patch(f"/tasks/{t2['id']}", json={"status": "completed"})
    assert dispatch_due_reminders(db, now=due2) == 0


def test_mark_all_read(user, db):
    start = datetime.now(UTC) + timedelta(hours=1)
    _create(user, start, reminders=[5, 10])
    dispatch_due_reminders(db, now=start)
    assert user.post("/notifications/read-all").json() == {"updated": 2}
    assert user.get("/notifications/unread-count").json() == {"count": 0}
