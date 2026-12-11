"""Free-time finder and analytics."""
from datetime import UTC, datetime, timedelta

from app.models import Task
from app.models.enums import TaskStatus
from tests.test_events import iso, make_event
from tests.test_sharing import _share


def next_monday(weeks_ahead: int = 1) -> datetime:
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return today + timedelta(days=(7 - today.weekday()) % 7 or 7) + timedelta(weeks=weeks_ahead - 1)


def at(day: datetime, h: int, m: int = 0) -> datetime:
    return day.replace(hour=h, minute=m)


def _slots(user, day, duration=60, **params):
    r = user.get("/availability", params={"start": iso(day), "end": iso(day + timedelta(days=1)),
                                          "duration_minutes": duration, **params})
    assert r.status_code == 200, r.text
    return r.json()


def _hm(items):
    return [(datetime.fromisoformat(s["start"]).strftime("%H:%M"), datetime.fromisoformat(s["end"]).strftime("%H:%M"))
            for s in items]


def test_free_slots_respect_events_and_working_hours(user):
    mon = next_monday()
    make_event(user, start=at(mon, 9), end_at=iso(at(mon, 10, 30)), title="Standup")
    make_event(user, start=at(mon, 13), title="Lunch")
    make_event(user, start=at(mon, 15), title="Cancelled", status="cancelled")
    make_event(user, start=mon, end_at=iso(mon + timedelta(days=1)), all_day=True, title="Holiday")

    out = _slots(user, mon)
    assert _hm(out["free_periods"]) == [("10:30", "13:00"), ("14:00", "17:00")]
    # One suggestion per gap, spread out inside long gaps, at most three a day.
    assert _hm(out["slots"]) == [("10:30", "11:30"), ("14:00", "15:00"), ("16:00", "17:00")]

    # Weekends are outside working hours unless asked otherwise.
    sat = mon + timedelta(days=5)
    assert _slots(user, sat)["slots"] == []
    assert _hm(_slots(user, sat, working_hours_only="false")["slots"])[0] == ("00:00", "01:00")


def test_free_slots_with_people_who_shared_their_calendar(make_user):
    me, bob, eve = make_user(), make_user(), make_user()
    _share(bob, me, "free_busy")
    mon = next_monday()
    make_event(me, start=at(mon, 9), end_at=iso(at(mon, 12)))
    make_event(bob, start=at(mon, 12), end_at=iso(at(mon, 16)), title="Private")

    out = _slots(me, mon, **{"with": [bob.user["email"], eve.user["email"]]})
    assert _hm(out["free_periods"]) == [("16:00", "17:00")]
    people = {p["email"]: p for p in out["participants"]}
    assert people[bob.user["email"]]["included"] is True
    assert people[eve.user["email"]]["included"] is False


def test_availability_validation(user):
    mon = next_monday()
    r = user.get("/availability", params={"start": iso(mon), "end": iso(mon + timedelta(days=40))})
    assert r.status_code == 400
    r = user.get("/availability", params={"start": iso(mon), "end": iso(mon), "duration_minutes": 30})
    assert r.status_code == 400
    # The past is never suggested.
    past = next_monday() - timedelta(days=14)
    assert _slots(user, past)["slots"] == []


def test_analytics_report(user, db):
    mon = next_monday(2)
    work = next(c for c in user.get("/calendars").json() if c["name"] == "Work")
    cat = next(c for c in user.get("/categories").json() if c["name"] == "Work")
    make_event(user, start=at(mon, 9), title="Sync", attendees=[{"email": "a@example.com"}])
    make_event(user, start=at(mon, 13), end_at=iso(at(mon, 15)), title="Deep work", calendar_id=work["id"],
               category_id=cat["id"])
    make_event(user, start=mon + timedelta(days=1), end_at=iso(mon + timedelta(days=2)), all_day=True, title="Off")
    make_event(user, start=at(mon + timedelta(days=2), 10), title="Nope", status="cancelled")
    make_event(user, start=at(mon - timedelta(days=7), 9), title="Last week")

    task = user.post("/tasks", json={"title": "Report", "due_at": iso(at(mon, 17))}).json()
    row = db.get(Task, task["id"])
    row.status, row.completed_at = TaskStatus.completed, at(mon, 16)
    db.flush()

    r = user.get("/analytics", params={"start": iso(mon), "end": iso(mon + timedelta(days=7))})
    assert r.status_code == 200, r.text
    a = r.json()
    t = a["totals"]
    assert (t["events"], t["event_hours"], t["meeting_hours"], t["tasks_completed"]) == (3, 3.0, 1.0, 1)
    assert a["all_day_events"] == 1
    assert a["avg_event_minutes"] == 90.0
    assert a["working_hours"] == 40.0 and a["busy_working_hours"] == 3.0
    assert a["utilization"] == 0.075
    # Free working-time blocks of 2 h+: Mon 10-13 and 15-17, then four full days.
    assert t["focus_hours"] == 37.0
    assert a["busiest_day"]["event_hours"] == 3.0
    assert len(a["daily"]) == 7 and a["daily"][0]["tasks_completed"] == 1
    assert a["by_weekday"][0] == 3.0 and sum(a["by_weekday"]) == 3.0
    assert a["by_hour"][9] == 1.0 and a["by_hour"][13] == 1.0 and a["by_hour"][14] == 1.0
    assert {b["name"]: b["hours"] for b in a["by_calendar"]} == {"Personal": 1.0, "Work": 2.0}
    assert {b["name"]: b["hours"] for b in a["by_category"]} == {"Work": 2.0, "Uncategorized": 1.0}
    assert a["tasks"]["due"] == 1 and a["tasks"]["completed_on_time"] == 1
    assert a["previous"]["events"] == 1 and a["previous"]["event_hours"] == 1.0

    assert user.get("/analytics", params={"start": iso(mon), "end": iso(mon + timedelta(days=400))}).status_code == 400


def test_analytics_ignores_calendars_shared_with_me(make_user):
    me, bob = make_user(), make_user()
    cal, _ = _share(bob, me, "view")
    mon = next_monday(2)
    make_event(bob, start=at(mon, 9), calendar_id=cal["id"])
    a = me.get("/analytics", params={"start": iso(mon), "end": iso(mon + timedelta(days=7))}).json()
    assert a["totals"]["events"] == 0 and a["busy_working_hours"] == 0.0
