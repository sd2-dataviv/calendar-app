from datetime import UTC, datetime, timedelta


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def future(hours=24):
    return (datetime.now(UTC) + timedelta(hours=hours)).replace(minute=0, second=0, microsecond=0)


def make_event(user, **over):
    start = over.pop("start", future())
    body = {
        "title": "Planning",
        "start_at": iso(start),
        "end_at": iso(start + timedelta(hours=1)),
        "timezone": "UTC",
        **over,
    }
    r = user.post("/events", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_create_defaults_to_default_calendar_and_reminder(user):
    ev = make_event(user)
    assert ev["calendar"]["is_default"] is True
    assert [r["minutes_before"] for r in ev["reminders"]] == [10]  # user's default


def test_create_with_category_calendar_attendees(user):
    work = next(c for c in user.get("/calendars").json() if c["type"] == "professional")
    meeting = next(c for c in user.get("/categories").json() if c["name"] == "Meeting")
    ev = make_event(
        user,
        calendar_id=work["id"],
        category_id=meeting["id"],
        location="Room 1",
        reminders=[30, 5, 5],
        attendees=[{"email": "Bob@Example.com", "name": "Bob"}, {"email": "bob@example.com"}],
    )
    assert ev["calendar_id"] == work["id"]
    assert ev["category"]["name"] == "Meeting"
    assert [r["minutes_before"] for r in ev["reminders"]] == [5, 30]
    assert [a["email"] for a in ev["attendees"]] == ["bob@example.com"]


def test_get_update_delete(user):
    ev = make_event(user)
    assert user.get(f"/events/{ev['id']}").json()["title"] == "Planning"
    start = future(48)
    r = user.put(
        f"/events/{ev['id']}",
        json={
            "title": "Moved",
            "start_at": iso(start),
            "end_at": iso(start + timedelta(minutes=30)),
            "timezone": "Asia/Kolkata",
            "status": "tentative",
            "reminders": [15],
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["title"] == "Moved"
    assert body["status"] == "tentative"
    assert [x["minutes_before"] for x in body["reminders"]] == [15]
    assert body["reminders"][0]["remind_at"] == iso(start - timedelta(minutes=15))
    assert user.delete(f"/events/{ev['id']}").status_code == 204
    assert user.get(f"/events/{ev['id']}").status_code == 404


def test_end_before_start_rejected(user):
    start = future()
    r = user.post(
        "/events",
        json={"title": "x", "start_at": iso(start), "end_at": iso(start - timedelta(hours=1))},
    )
    assert r.status_code == 422


def test_naive_datetime_rejected(user):
    r = user.post(
        "/events", json={"title": "x", "start_at": "2027-01-01T10:00:00", "end_at": "2027-01-01T11:00:00"}
    )
    assert r.status_code == 422


def test_range_query_includes_overlapping_events(user):
    base = datetime(2027, 3, 10, tzinfo=UTC)
    inside = make_event(user, title="inside", start=base + timedelta(hours=10))
    spans_start = make_event(
        user, title="spans-start", start=base - timedelta(hours=1),
        end_at=iso(base + timedelta(hours=1)),
    )
    ends_at_start = make_event(
        user, title="ends-at-start", start=base - timedelta(hours=2), end_at=iso(base)
    )
    after = make_event(user, title="after", start=base + timedelta(days=1))
    r = user.get("/events", params={"start": iso(base), "end": iso(base + timedelta(days=1))})
    assert r.status_code == 200
    titles = {e["title"] for e in r.json()}
    assert titles == {"inside", "spans-start"}
    del inside, spans_start, ends_at_start, after


def test_range_filters_by_calendar_type(user):
    work = next(c for c in user.get("/calendars").json() if c["type"] == "professional")
    base = datetime(2027, 4, 1, 9, tzinfo=UTC)
    make_event(user, title="personal", start=base)
    make_event(user, title="work", start=base, calendar_id=work["id"])
    params = {"start": iso(base - timedelta(days=1)), "end": iso(base + timedelta(days=1))}
    assert {e["title"] for e in user.get("/events", params={**params, "type": "professional"}).json()} == {"work"}
    assert {e["title"] for e in user.get("/events", params={**params, "type": "personal"}).json()} == {"personal"}


def test_range_validation(user):
    s = datetime(2027, 1, 1, tzinfo=UTC)
    r = user.get("/events", params={"start": iso(s), "end": iso(s - timedelta(days=1))})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_range"
    r = user.get("/events", params={"start": iso(s), "end": iso(s + timedelta(days=500))})
    assert r.status_code == 400


def test_all_day_events_are_normalized_to_floating_dates(user):
    ev = make_event(
        user,
        title="Holiday",
        all_day=True,
        start=datetime(2027, 5, 1, 13, 30, tzinfo=UTC),
        end_at="2027-05-02T00:00:00Z",
        timezone="Asia/Kolkata",
    )
    assert ev["start_at"] == "2027-05-01T00:00:00Z"
    assert ev["end_at"] == "2027-05-02T00:00:00Z"
    assert ev["reminders"] == []  # no default reminder for all-day events
    # Visible to a viewer whose local day window is offset from UTC.
    r = user.get("/events", params={"start": "2027-04-30T18:30:00Z", "end": "2027-05-01T18:30:00Z"})
    assert [e["title"] for e in r.json()] == ["Holiday"]


def test_category_delete_nulls_event_category(user):
    cat = user.post("/categories", json={"name": "Temp", "color": "#123456"}).json()
    ev = make_event(user, category_id=cat["id"])
    assert user.delete(f"/categories/{cat['id']}").status_code == 204
    assert user.get(f"/events/{ev['id']}").json()["category_id"] is None


def test_calendar_crud_and_default_protection(user):
    cal = user.post("/calendars", json={"name": "Gym", "color": "#ABCDEF", "type": "personal"}).json()
    assert cal["color"] == "#abcdef"
    assert user.patch(f"/calendars/{cal['id']}", json={"name": "Fitness"}).json()["name"] == "Fitness"
    assert user.post("/calendars", json={"name": "Bad", "color": "red"}).status_code == 422
    default = next(c for c in user.get("/calendars").json() if c["is_default"])
    r = user.delete(f"/calendars/{default['id']}")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "default_calendar"
    ev = make_event(user, calendar_id=cal["id"])
    assert user.delete(f"/calendars/{cal['id']}").status_code == 204
    assert user.get(f"/events/{ev['id']}").status_code == 404
