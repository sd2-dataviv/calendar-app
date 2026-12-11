"""iCalendar export / import."""
from datetime import UTC, datetime, timedelta

from icalendar import Calendar as ICalendar

from tests.test_events import iso
from tests.test_recurrence import body_from, key, listing, series


def export(user, calendar_id=None) -> bytes:
    path = f"/calendars/{calendar_id}/export.ics" if calendar_id else "/calendars/export.ics"
    r = user.get(path)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/calendar")
    assert "attachment" in r.headers["content-disposition"]
    return r.content


def do_import(user, calendar_id, content: bytes, name="file.ics"):
    return user.post(f"/calendars/{calendar_id}/import", files={"file": (name, content, "text/calendar")})


def default_calendar(user):
    return next(c for c in user.get("/calendars").json() if c["is_default"])


def comparable(events):
    return [
        (e["title"], e["start_at"], e["end_at"], e["all_day"], e["location"],
         sorted(r["minutes_before"] for r in e["reminders"]),
         sorted((a["email"], a["response_status"]) for a in e["attendees"]),
         e["category"]["name"] if e["category"] else None)
        for e in events
    ]


def test_round_trip_preserves_series_exceptions_and_details(user, make_user):
    cats = {c["name"]: c for c in user.get("/categories").json()}
    start = datetime(2027, 3, 1, 14, tzinfo=UTC)  # 09:00 New York
    ev = series(
        user, start, "FREQ=WEEKLY;BYDAY=MO;COUNT=6", tz="America/New_York", reminders=[10, 60],
        location="Room 1", category_id=cats["Meeting"]["id"],
        attendees=[{"email": "ann@example.com", "name": "Ann", "response_status": "accepted"}],
    )
    user.delete(f"/events/{ev['id']}/occurrences/{key(start + timedelta(weeks=1))}")
    third = start + timedelta(weeks=2) - timedelta(hours=1)  # DST: 09:00 EDT is 13:00Z
    moved = third + timedelta(hours=2)
    user.put(
        f"/events/{ev['id']}/occurrences/{key(third)}", params={"scope": "this"},
        json=body_from(ev, title="Moved", start_at=iso(moved), end_at=iso(moved + timedelta(hours=1)), rrule=None),
    )
    holiday = datetime(2027, 3, 20, tzinfo=UTC)
    user.post("/events", json={"title": "Trip", "start_at": iso(holiday), "end_at": iso(holiday + timedelta(days=2)),
                               "all_day": True, "reminders": []})
    window = (datetime(2027, 2, 1, tzinfo=UTC), datetime(2027, 5, 1, tzinfo=UTC))
    before = listing(user, *window)
    assert len(before) == 6  # 5 occurrences + the trip

    ics = export(user, default_calendar(user)["id"])
    text = ics.decode()
    assert "RRULE:FREQ=WEEKLY;COUNT=6;BYDAY=MO" in text or "RRULE:FREQ=WEEKLY;BYDAY=MO;COUNT=6" in text
    assert "DTSTART;TZID=America/New_York:20270301T090000" in text
    assert "EXDATE;TZID=America/New_York:20270308T090000" in text
    assert "RECURRENCE-ID;TZID=America/New_York:20270315T090000" in text
    assert "BEGIN:VTIMEZONE" in text and "BEGIN:VALARM" in text and "TRIGGER:-PT10M" in text
    assert "DTSTART;VALUE=DATE:20270320" in text and "DTEND;VALUE=DATE:20270322" in text
    assert "mailto:ann@example.com" in text and "CATEGORIES:Meeting" in text

    other = make_user()
    r = do_import(other, default_calendar(other)["id"], ics)
    assert r.status_code == 200, r.text
    assert r.json() == {"created": 2, "updated": 0, "skipped": 0, "errors": []}
    after = listing(other, *window)
    assert comparable(after) == comparable(before)
    assert [e["is_recurring"] for e in after] == [e["is_recurring"] for e in before]

    # Re-importing the same file updates in place.
    again = do_import(other, default_calendar(other)["id"], ics).json()
    assert again == {"created": 0, "updated": 2, "skipped": 0, "errors": []}
    assert comparable(listing(other, *window)) == comparable(before)

    # Exporting the imported copy keeps the original UIDs.
    uids = {c.get("uid") for c in ICalendar.from_ical(export(other)).walk("VEVENT")}
    assert f"{ev['id']}@mycalendar" in uids


EXTERNAL = b"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Other App//EN
BEGIN:VTIMEZONE
TZID:W. Europe Standard Time
BEGIN:STANDARD
DTSTART:16010101T030000
TZOFFSETFROM:+0200
TZOFFSETTO:+0100
RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10
END:STANDARD
BEGIN:DAYLIGHT
DTSTART:16010101T020000
TZOFFSETFROM:+0100
TZOFFSETTO:+0200
RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=3
END:DAYLIGHT
END:VTIMEZONE
BEGIN:VEVENT
UID:weekly-1@other
SUMMARY:Team sync
DTSTART;TZID=W. Europe Standard Time:20270104T100000
DURATION:PT30M
RRULE:FREQ=WEEKLY;COUNT=4
STATUS:TENTATIVE
BEGIN:VALARM
ACTION:DISPLAY
TRIGGER:-PT15M
END:VALARM
BEGIN:VALARM
ACTION:DISPLAY
TRIGGER;RELATED=END:PT0M
END:VALARM
END:VEVENT
BEGIN:VEVENT
UID:weekly-1@other
RECURRENCE-ID;TZID=W. Europe Standard Time:20270111T100000
DTSTART;TZID=W. Europe Standard Time:20270111T100000
DTEND;TZID=W. Europe Standard Time:20270111T103000
SUMMARY:Team sync (cancelled)
STATUS:CANCELLED
END:VEVENT
BEGIN:VEVENT
UID:floating-1@other
SUMMARY:Floating lunch
DTSTART:20270105T120000
DTEND:20270105T130000
LOCATION:Cafe
ATTENDEE;CN=Bo;PARTSTAT=DECLINED:MAILTO:Bo@Example.com
ATTENDEE:mailto:not-an-email
END:VEVENT
BEGIN:VEVENT
UID:allday-1@other
SUMMARY:Conference
DTSTART;VALUE=DATE:20270110
END:VEVENT
BEGIN:VEVENT
UID:hourly@other
SUMMARY:Too often
DTSTART:20270106T080000Z
DTEND:20270106T081000Z
RRULE:FREQ=HOURLY;COUNT=3
END:VEVENT
BEGIN:VEVENT
UID:broken@other
SUMMARY:No start
END:VEVENT
BEGIN:VEVENT
SUMMARY:No uid
DTSTART:20270107T080000Z
END:VEVENT
END:VCALENDAR
"""


def test_import_external_file(make_user):
    user = make_user(timezone="Asia/Kolkata")
    cal = default_calendar(user)
    r = do_import(user, cal["id"], EXTERNAL)
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["created"] == 5 and res["skipped"] == 1
    assert any("broken@other" in e and "DTSTART" in e for e in res["errors"])
    assert any("hourly@other" in e and "first occurrence" in e for e in res["errors"])

    got = listing(user, datetime(2027, 1, 1, tzinfo=UTC), datetime(2027, 2, 15, tzinfo=UTC))
    by_title: dict[str, list] = {}
    for e in got:
        by_title.setdefault(e["title"], []).append(e)

    sync = by_title["Team sync"]
    # Windows zone name mapped to Europe/Berlin; 10:00 CET = 09:00Z. The cancelled one is an EXDATE.
    assert [e["start_at"] for e in sync] == ["2027-01-04T09:00:00Z", "2027-01-18T09:00:00Z", "2027-01-25T09:00:00Z"]
    assert sync[0]["timezone"] == "Europe/Berlin" and sync[0]["end_at"] == "2027-01-04T09:30:00Z"
    assert sync[0]["status"] == "tentative"
    assert [x["minutes_before"] for x in sync[0]["reminders"]] == [15]

    lunch = by_title["Floating lunch"][0]
    # Floating time is read in the importing user's zone (IST = UTC+5:30).
    assert lunch["start_at"] == "2027-01-05T06:30:00Z" and lunch["timezone"] == "Asia/Kolkata"
    assert [(a["email"], a["name"], a["response_status"]) for a in lunch["attendees"]] == [
        ("bo@example.com", "Bo", "declined")
    ]

    conf = by_title["Conference"][0]
    assert conf["all_day"] is True and conf["start_at"] == "2027-01-10T00:00:00Z"
    assert conf["end_at"] == "2027-01-11T00:00:00Z"

    assert len(by_title["Too often"]) == 1 and by_title["Too often"][0]["is_recurring"] is False
    assert len(by_title["No uid"]) == 1
    # Components without a UID still match on re-import.
    again = do_import(user, cal["id"], EXTERNAL).json()
    assert again["created"] == 0 and again["updated"] == 5


def test_import_rejects_bad_input(user, make_user):
    cal = default_calendar(user)
    r = do_import(user, cal["id"], b"this is not a calendar")
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_ics"
    # Another user's calendar is invisible.
    other = make_user()
    assert do_import(other, cal["id"], EXTERNAL).status_code == 404
    assert other.get(f"/calendars/{cal['id']}/export.ics").status_code == 404


def test_import_too_large(user, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "ics_max_bytes", 100)
    r = do_import(user, default_calendar(user)["id"], EXTERNAL)
    assert r.status_code == 400 and "too large" in r.json()["error"]["message"]


def test_export_all_contains_every_calendar(user):
    cals = user.get("/calendars").json()
    for c in cals:
        user.post("/events", json={"title": f"In {c['name']}", "start_at": "2027-01-01T09:00:00Z",
                                   "end_at": "2027-01-01T10:00:00Z", "calendar_id": c["id"]})
    text = export(user).decode()
    for c in cals:
        assert f"SUMMARY:In {c['name']}" in text
