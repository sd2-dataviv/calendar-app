from datetime import UTC, datetime, timedelta

from freezegun import freeze_time

from tests.test_events import iso


def test_dashboard_respects_user_timezone(make_user):
    # 2027-06-15 20:00 UTC == 2027-06-16 01:30 in Asia/Kolkata.
    with freeze_time("2027-06-15T20:00:00Z"):
        ist = make_user(timezone="Asia/Kolkata")
        utc = make_user(timezone="UTC")
        for u in (ist, utc):
            # 2027-06-16 04:00 UTC — "today" in Kolkata, "tomorrow" in UTC.
            s = datetime(2027, 6, 16, 4, tzinfo=UTC)
            u.post("/events", json={"title": "Morning", "start_at": iso(s), "end_at": iso(s + timedelta(hours=1))})
            u.post("/tasks", json={"title": "Overdue", "due_at": "2027-06-15T10:00:00Z"})

        s_ist = ist.get("/dashboard/summary").json()
        s_utc = utc.get("/dashboard/summary").json()

    assert [e["title"] for e in s_ist["today_events"]] == ["Morning"]
    assert s_ist["upcoming_events"] == []
    assert s_utc["today_events"] == []
    assert [e["title"] for e in s_utc["upcoming_events"]] == ["Morning"]
    assert [t["title"] for t in s_ist["overdue_tasks"]] == ["Overdue"]
    assert s_ist["open_task_count"] == 1


def test_dashboard_all_day_event_today(make_user):
    with freeze_time("2027-06-15T20:00:00Z"):
        ist = make_user(timezone="Asia/Kolkata")
        ist.post(
            "/events",
            json={"title": "Holiday", "all_day": True, "start_at": "2027-06-16T00:00:00Z",
                  "end_at": "2027-06-17T00:00:00Z", "timezone": "Asia/Kolkata"},
        )
        summary = ist.get("/dashboard/summary").json()
    assert [e["title"] for e in summary["today_events"]] == ["Holiday"]


def test_search_events_and_tasks(user):
    s = datetime(2027, 2, 1, 9, tzinfo=UTC)
    user.post("/events", json={"title": "Quarterly review", "start_at": iso(s), "end_at": iso(s + timedelta(hours=1)),
                               "location": "Board room"})
    user.post("/tasks", json={"title": "Prepare review slides", "description": "for Q1"})
    user.post("/tasks", json={"title": "Unrelated"})

    r = user.get("/search", params={"q": "REVIEW"}).json()
    assert [e["title"] for e in r["events"]] == ["Quarterly review"]
    assert [t["title"] for t in r["tasks"]] == ["Prepare review slides"]
    assert user.get("/search", params={"q": "board"}).json()["events"][0]["location"] == "Board room"
    # LIKE wildcards are treated literally.
    assert user.get("/search", params={"q": "%"}).json() == {
        "query": "%", "events": [], "tasks": [], "event_total": 0, "task_total": 0
    }
    assert user.get("/search", params={"q": ""}).status_code == 422
