"""Advanced search: filters, recurring expansion within a date range, pagination."""
from datetime import UTC, datetime, timedelta

from tests.test_events import iso
from tests.test_recurrence import series


def _seed(user):
    cats = {c["name"]: c for c in user.get("/categories").json()}
    cals = {c["name"]: c for c in user.get("/calendars").json()}
    start = datetime(2027, 5, 3, 9, tzinfo=UTC)
    series(user, start, "FREQ=WEEKLY;COUNT=4", title="Design review", category_id=cats["Meeting"]["id"],
           calendar_id=cals["Work"]["id"],
           attendees=[{"email": "lee@corp.example"}])
    user.post("/events", json={"title": "Review dentist bill", "start_at": iso(start), "reminders": [],
                               "end_at": iso(start + timedelta(hours=1)), "status": "tentative",
                               "calendar_id": cals["Personal"]["id"]})
    user.post("/tasks", json={"title": "Review budget", "priority": "high", "due_at": iso(start)})
    user.post("/tasks", json={"title": "Review notes", "priority": "low", "status": "completed"})
    return cats, cals, start


def test_text_search_lists_series_once(user):
    _seed(user)
    r = user.get("/search", params={"q": "review"}).json()
    assert sorted(e["title"] for e in r["events"]) == ["Design review", "Review dentist bill"]
    series_hit = next(e for e in r["events"] if e["title"] == "Design review")
    assert series_hit["is_recurring"] and series_hit["rrule"] == "FREQ=WEEKLY;COUNT=4"
    assert r["event_total"] == 2 and r["task_total"] == 2


def test_date_range_expands_occurrences(user):
    _, _, start = _seed(user)
    r = user.get("/search", params={"q": "design", "start": iso(start + timedelta(days=1)),
                                    "end": iso(start + timedelta(days=30))}).json()
    assert [e["start_at"] for e in r["events"]] == [iso(start + timedelta(weeks=i)) for i in (1, 2, 3)]
    assert r["event_total"] == 3


def test_filters(user):
    cats, cals, start = _seed(user)
    by_cat = user.get("/search", params={"category_id": cats["Meeting"]["id"]}).json()
    assert [e["title"] for e in by_cat["events"]] == ["Design review"]
    assert by_cat["tasks"] == []  # category is an event-only filter

    by_cal = user.get("/search", params={"q": "review", "calendar_id": cals["Personal"]["id"]}).json()
    assert [e["title"] for e in by_cal["events"]] == ["Review dentist bill"]

    tentative = user.get("/search", params={"event_status": "tentative"}).json()
    assert [e["title"] for e in tentative["events"]] == ["Review dentist bill"]

    who = user.get("/search", params={"attendee": "LEE@corp"}).json()
    assert [e["title"] for e in who["events"]] == ["Design review"]

    high = user.get("/search", params={"priority": "high"}).json()
    assert [t["title"] for t in high["tasks"]] == ["Review budget"] and high["events"] == []
    done = user.get("/search", params={"q": "review", "task_status": "completed"}).json()
    assert [t["title"] for t in done["tasks"]] == ["Review notes"]

    only_tasks = user.get("/search", params={"q": "review", "types": "tasks"}).json()
    assert only_tasks["events"] == [] and len(only_tasks["tasks"]) == 2


def test_pagination_and_validation(user, make_user):
    _seed(user)
    page1 = user.get("/search", params={"q": "review", "types": "tasks", "limit": 1}).json()
    page2 = user.get("/search", params={"q": "review", "types": "tasks", "limit": 1, "offset": 1}).json()
    assert page1["task_total"] == 2 and len(page1["tasks"]) == 1
    assert page1["tasks"][0]["id"] != page2["tasks"][0]["id"]

    r = user.get("/search")
    assert r.status_code == 422 and r.json()["error"]["code"] == "empty_search"
    r = user.get("/search", params={"q": "x", "start": "2027-01-01T00:00:00Z", "end": "2029-01-01T00:00:00Z"})
    assert r.status_code == 400
    # Other users see nothing.
    assert make_user().get("/search", params={"q": "review"}).json()["event_total"] == 0
