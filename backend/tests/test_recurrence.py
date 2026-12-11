"""Recurring events: RRULE validation, expansion (DST, all-day), and per-occurrence edits."""
from datetime import UTC, datetime, timedelta

import pytest

from tests.test_events import iso


def key(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def series(user, start: datetime, rrule: str, *, hours=1, tz="UTC", **over):
    body = {
        "title": "Standup",
        "start_at": iso(start),
        "end_at": iso(start + timedelta(hours=hours)),
        "timezone": tz,
        "rrule": rrule,
        "reminders": [],
        **over,
    }
    r = user.post("/events", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def listing(user, start: datetime, end: datetime, **params):
    r = user.get("/events", params={"start": iso(start), "end": iso(end), **params})
    assert r.status_code == 200, r.text
    return r.json()


def starts(events) -> list[str]:
    return [e["start_at"] for e in events]


def body_from(ev: dict, **over) -> dict:
    keys = ["title", "description", "location", "start_at", "end_at", "all_day", "timezone", "status",
            "calendar_id", "category_id"]
    out = {k: ev[k] for k in keys}
    out["reminders"] = [r["minutes_before"] for r in ev["reminders"]]
    out["attendees"] = [{"email": a["email"], "name": a["name"]} for a in ev["attendees"]]
    out["rrule"] = ev.get("rrule")
    out.update(over)
    return out


# ---------------------------------------------------------------------------
# Rules and expansion
# ---------------------------------------------------------------------------
def test_weekly_series_keeps_local_time_across_dst(user):
    # 09:00 New York every Monday; DST starts Sunday 14 March 2027.
    start = datetime(2027, 3, 1, 14, tzinfo=UTC)  # 09:00 EST
    ev = series(user, start, "FREQ=WEEKLY;BYDAY=MO;COUNT=4", tz="America/New_York")
    assert ev["is_recurring"] is True and ev["rrule"] == "FREQ=WEEKLY;BYDAY=MO;COUNT=4"

    got = listing(user, datetime(2027, 2, 1, tzinfo=UTC), datetime(2027, 5, 1, tzinfo=UTC))
    assert starts(got) == [
        "2027-03-01T14:00:00Z",
        "2027-03-08T14:00:00Z",
        "2027-03-15T13:00:00Z",  # 09:00 EDT
        "2027-03-22T13:00:00Z",
    ]
    assert {e["id"] for e in got} == {ev["id"]}
    assert got[2]["occurrence_id"] == f"{ev['id']}:20270315T130000Z"
    assert all(e["recurring_event_id"] == ev["id"] for e in got)
    # Durations are preserved per occurrence.
    assert got[3]["end_at"] == "2027-03-22T14:00:00Z"


def test_all_day_series_and_window_edges(user):
    start = datetime(2027, 6, 1, tzinfo=UTC)
    ev = series(user, start, "FREQ=DAILY;COUNT=3", hours=24, all_day=True)
    assert ev["all_day"] is True
    got = listing(user, datetime(2027, 6, 2, tzinfo=UTC), datetime(2027, 6, 30, tzinfo=UTC))
    assert starts(got) == ["2027-06-02T00:00:00Z", "2027-06-03T00:00:00Z"]


def test_until_is_normalized_to_utc_and_inclusive(user):
    start = datetime(2027, 3, 1, 14, tzinfo=UTC)
    ev = series(user, start, "freq=daily;until=20270305", tz="America/New_York")
    # A date-only UNTIL runs through the end of that local day.
    assert ev["rrule"] == "FREQ=DAILY;UNTIL=20270306T045959Z"
    got = listing(user, start, start + timedelta(days=30))
    assert len(got) == 5 and got[-1]["start_at"] == "2027-03-05T14:00:00Z"


def test_unbounded_series_reaches_far_future(user):
    start = datetime(2027, 1, 4, 9, tzinfo=UTC)
    series(user, start, "FREQ=MONTHLY;BYMONTHDAY=4")
    got = listing(user, datetime(2031, 1, 1, tzinfo=UTC), datetime(2031, 3, 1, tzinfo=UTC))
    assert starts(got) == ["2031-01-04T09:00:00Z", "2031-02-04T09:00:00Z"]


@pytest.mark.parametrize(
    "rule",
    [
        "FREQ=HOURLY",
        "FREQ=DAILY;COUNT=2;UNTIL=20270101",
        "FREQ=DAILY;BYHOUR=9",
        "FREQ=DAILY;COUNT=0",
        "FREQ=DAILY;COUNT=5000",
        "FREQ=WEEKLY;BYDAY=XX",
        "nonsense",
        "FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=30",  # never occurs
    ],
)
def test_invalid_rules_are_rejected(user, rule):
    r = user.post(
        "/events",
        json={"title": "x", "start_at": "2027-01-01T09:00:00Z", "end_at": "2027-01-01T10:00:00Z", "rrule": rule},
    )
    assert r.status_code == 422, r.text
    assert r.json()["error"]["code"] == "invalid_recurrence"


def test_blank_rrule_means_single_event(user):
    ev = series(user, datetime(2027, 1, 1, 9, tzinfo=UTC), "  ")
    assert ev["rrule"] is None and ev["is_recurring"] is False and ev["occurrence_id"] == ev["id"]


def test_filters_apply_to_series(user):
    cats = user.get("/categories").json()
    work = next(c for c in cats if c["name"] == "Work")
    start = datetime(2027, 1, 4, 9, tzinfo=UTC)
    series(user, start, "FREQ=DAILY;COUNT=3", category_id=work["id"])
    series(user, start, "FREQ=DAILY;COUNT=3", title="Tentative thing", status="tentative")
    end = start + timedelta(days=7)
    assert len(listing(user, start, end, category_id=work["id"])) == 3
    assert {e["title"] for e in listing(user, start, end, status="tentative")} == {"Tentative thing"}
    assert len(listing(user, start, end, status=["tentative", "confirmed"])) == 6


# ---------------------------------------------------------------------------
# This event / this and following / all events
# ---------------------------------------------------------------------------
@pytest.fixture
def daily(user):
    start = datetime(2027, 4, 5, 9, tzinfo=UTC)
    ev = series(user, start, "FREQ=DAILY;COUNT=5")
    return ev, start


def window(start):
    return start - timedelta(days=1), start + timedelta(days=30)


def test_edit_single_occurrence(user, daily):
    ev, start = daily
    third = start + timedelta(days=2)
    moved = third + timedelta(hours=3)
    body = body_from(ev, title="Moved standup", start_at=iso(moved), end_at=iso(moved + timedelta(hours=1)), rrule=None)
    r = user.put(f"/events/{ev['id']}/occurrences/{key(third)}", params={"scope": "this"}, json=body)
    assert r.status_code == 200, r.text
    ov = r.json()
    assert ov["id"] != ev["id"] and ov["recurring_event_id"] == ev["id"]
    assert ov["occurrence_id"] == f"{ev['id']}:{key(third)}"  # same identity as before the edit
    assert ov["original_start_at"] == iso(third) and ov["rrule"] == ev["rrule"]

    got = listing(user, *window(start))
    assert len(got) == 5
    assert [e["title"] for e in got].count("Moved standup") == 1
    assert iso(moved) in starts(got) and iso(third) not in starts(got)

    # Editing the same occurrence again updates the override rather than adding one.
    again = user.put(
        f"/events/{ev['id']}/occurrences/{key(third)}", params={"scope": "this"}, json={**body, "title": "Again"}
    ).json()
    assert again["id"] == ov["id"]
    assert len(listing(user, *window(start))) == 5

    # The master itself is unchanged.
    master = user.get(f"/events/{ev['id']}").json()
    assert master["title"] == "Standup" and master["start_at"] == iso(start)


def test_override_cannot_carry_its_own_rule(user, daily):
    ev, start = daily
    ov = user.put(
        f"/events/{ev['id']}/occurrences/{key(start + timedelta(days=1))}", params={"scope": "this"},
        json=body_from(ev, start_at=iso(start + timedelta(days=1)), end_at=iso(start + timedelta(days=1, hours=1)),
                       rrule=None),
    ).json()
    r = user.put(f"/events/{ov['id']}", json=body_from(ov, rrule="FREQ=DAILY"))
    assert r.status_code == 400 and r.json()["error"]["code"] == "override_recurrence"


def test_delete_single_occurrence(user, daily):
    ev, start = daily
    second = start + timedelta(days=1)
    assert user.delete(f"/events/{ev['id']}/occurrences/{key(second)}").status_code == 204
    got = listing(user, *window(start))
    assert len(got) == 4 and iso(second) not in starts(got)
    # It is gone now.
    r = user.delete(f"/events/{ev['id']}/occurrences/{key(second)}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "occurrence_not_found"


def test_deleting_edited_occurrence_row_removes_the_occurrence(user, daily):
    ev, start = daily
    second = start + timedelta(days=1)
    ov = user.put(
        f"/events/{ev['id']}/occurrences/{key(second)}", params={"scope": "this"},
        json=body_from(ev, title="Edited", start_at=iso(second), end_at=iso(second + timedelta(hours=1)), rrule=None),
    ).json()
    assert user.delete(f"/events/{ov['id']}").status_code == 204
    got = listing(user, *window(start))
    assert len(got) == 4 and "Edited" not in [e["title"] for e in got]


def test_edit_this_and_following_splits_series(user, daily):
    ev, start = daily
    third = start + timedelta(days=2)
    later = third + timedelta(hours=2)
    body = body_from(ev, title="Late standup", start_at=iso(later), end_at=iso(later + timedelta(hours=1)))
    r = user.put(f"/events/{ev['id']}/occurrences/{key(third)}", params={"scope": "following"}, json=body)
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["id"] != ev["id"]
    # COUNT=5 split after 2 occurrences leaves 3 for the new series.
    assert new["rrule"] == "FREQ=DAILY;COUNT=3"

    got = listing(user, *window(start))
    assert [e["title"] for e in got] == ["Standup", "Standup", "Late standup", "Late standup", "Late standup"]
    assert starts(got)[2:] == [iso(later + timedelta(days=i)) for i in range(3)]
    old = user.get(f"/events/{ev['id']}").json()
    assert "UNTIL=" in old["rrule"] and "COUNT" not in old["rrule"]


def test_edit_following_from_first_occurrence_edits_whole_series(user, daily):
    ev, start = daily
    r = user.put(
        f"/events/{ev['id']}/occurrences/{key(start)}", params={"scope": "following"},
        json=body_from(ev, title="Renamed"),
    )
    assert r.json()["id"] == ev["id"]
    assert {e["title"] for e in listing(user, *window(start))} == {"Renamed"}


def test_delete_this_and_following(user, daily):
    ev, start = daily
    fourth = start + timedelta(days=3)
    r = user.delete(f"/events/{ev['id']}/occurrences/{key(fourth)}", params={"scope": "following"})
    assert r.status_code == 204
    assert len(listing(user, *window(start))) == 3
    # From the first occurrence, "following" removes the whole series.
    user.delete(f"/events/{ev['id']}/occurrences/{key(start)}", params={"scope": "following"})
    assert listing(user, *window(start)) == []
    assert user.get(f"/events/{ev['id']}").status_code == 404


def test_changing_series_timing_resets_exceptions(user, daily):
    ev, start = daily
    second = start + timedelta(days=1)
    user.delete(f"/events/{ev['id']}/occurrences/{key(second)}")
    user.put(
        f"/events/{ev['id']}/occurrences/{key(start + timedelta(days=2))}", params={"scope": "this"},
        json=body_from(ev, title="Edited", start_at=iso(start + timedelta(days=2)),
                       end_at=iso(start + timedelta(days=2, hours=1)), rrule=None),
    )
    # Renaming only keeps exceptions.
    user.put(f"/events/{ev['id']}", json=body_from(ev, title="Renamed"))
    got = listing(user, *window(start))
    assert len(got) == 4 and "Edited" in [e["title"] for e in got]
    # Moving the series drops them.
    shifted = start + timedelta(hours=1)
    user.put(f"/events/{ev['id']}", json=body_from(ev, start_at=iso(shifted), end_at=iso(shifted + timedelta(hours=1))))
    got = listing(user, *window(start))
    assert len(got) == 5 and {e["title"] for e in got} == {"Standup"}


def test_removing_rule_turns_series_into_single_event(user, daily):
    ev, start = daily
    r = user.put(f"/events/{ev['id']}", json=body_from(ev, rrule=None)).json()
    assert r["is_recurring"] is False
    assert len(listing(user, *window(start))) == 1


def test_occurrence_errors_and_isolation(user, make_user, daily):
    ev, start = daily
    bad = user.delete(f"/events/{ev['id']}/occurrences/{key(start + timedelta(hours=5))}")
    assert bad.status_code == 404
    assert user.delete(f"/events/{ev['id']}/occurrences/garbage").status_code == 422
    single = user.post(
        "/events", json={"title": "One", "start_at": iso(start), "end_at": iso(start + timedelta(hours=1))}
    ).json()
    r = user.delete(f"/events/{single['id']}/occurrences/{key(start)}")
    assert r.status_code == 400 and r.json()["error"]["code"] == "not_recurring"

    other = make_user()
    assert other.delete(f"/events/{ev['id']}/occurrences/{key(start)}").status_code == 404
    r = other.put(f"/events/{ev['id']}/occurrences/{key(start)}", params={"scope": "this"}, json=body_from(ev))
    assert r.status_code == 404
    assert listing(other, *window(start)) == []


# ---------------------------------------------------------------------------
# Conflicts
# ---------------------------------------------------------------------------
def test_conflicts_include_recurring_occurrences(user, daily):
    ev, start = daily
    third = start + timedelta(days=2)
    user.post("/events", json={"title": "All day", "start_at": iso(third), "end_at": iso(third), "all_day": True})
    user.post("/events", json={"title": "Cancelled", "start_at": iso(third), "end_at": iso(third + timedelta(hours=1)),
                               "status": "cancelled"})
    lunch = user.post("/events", json={"title": "Lunch", "start_at": iso(third + timedelta(minutes=30)),
                                       "end_at": iso(third + timedelta(hours=2))}).json()

    params = {"start": iso(third + timedelta(minutes=15)), "end": iso(third + timedelta(minutes=45))}
    got = user.get("/events/conflicts", params=params).json()
    assert sorted(e["title"] for e in got) == ["Lunch", "Standup"]
    # Excluding the event being edited (by occurrence, row or series id).
    got = user.get("/events/conflicts", params={**params, "exclude": [lunch["id"], ev["id"]]}).json()
    assert got == []
    # Touching edges don't conflict.
    edge = {"start": iso(third + timedelta(hours=2)), "end": iso(third + timedelta(hours=3))}
    assert user.get("/events/conflicts", params=edge).json() == []


def test_dashboard_lists_todays_occurrence(user):
    now = datetime.now(UTC)
    yesterday_noon = datetime(now.year, now.month, now.day, 12, tzinfo=UTC) - timedelta(days=1)
    series(user, yesterday_noon, "FREQ=DAILY", title="Daily check-in")
    summary = user.get("/dashboard/summary").json()
    today = [e for e in summary["today_events"] if e["title"] == "Daily check-in"]
    assert len(today) == 1 and today[0]["start_at"].startswith(now.date().isoformat())
    upcoming = [e for e in summary["upcoming_events"] if e["title"] == "Daily check-in"]
    assert len(upcoming) == 7


def test_dashboard_keeps_cancelled_occurrences_visible(make_user):
    """A cancelled event is still listed (struck through in the UI) rather than vanishing."""
    user = make_user(timezone="Asia/Kolkata")
    now = datetime.now(UTC)
    yesterday_noon = datetime(now.year, now.month, now.day, 12, tzinfo=UTC) - timedelta(days=1)
    series(user, yesterday_noon, "FREQ=DAILY", title="Called off", status="cancelled", tz="Asia/Kolkata")
    summary = user.get("/dashboard/summary").json()
    upcoming = [e for e in summary["upcoming_events"] if e["title"] == "Called off"]
    assert len(upcoming) == 7 and all(e["status"] == "cancelled" for e in upcoming)
    assert len([e for e in summary["today_events"] if e["title"] == "Called off"]) == 1
