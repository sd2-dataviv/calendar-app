"""Calendar sharing with other users: free/busy, view and edit roles."""
from datetime import timedelta

from sqlalchemy import select

from app.models import Notification, Reminder
from tests.test_events import future, iso, make_event
from tests.test_recurrence import key, series


def _share(owner, recipient, role="view", calendar=None):
    cal = calendar or owner.get("/calendars").json()[0]
    r = owner.post(f"/calendars/{cal['id']}/shares", json={"email": recipient.user["email"], "role": role})
    assert r.status_code == 201, r.text
    return cal, r.json()


def _window(start):
    return {"start": iso(start - timedelta(days=1)), "end": iso(start + timedelta(days=2))}


def test_shared_calendar_appears_for_recipient_with_owner_and_role(make_user, db):
    alice, bob = make_user(), make_user()
    cal, share = _share(alice, bob, "view")
    assert share["user"]["email"] == bob.user["email"] and share["role"] == "view"

    mine = alice.get("/calendars").json()
    assert next(c for c in mine if c["id"] == cal["id"])["share_count"] == 1
    assert all(c["access_role"] == "owner" and c["owner"] is None for c in mine)

    theirs = bob.get("/calendars").json()
    shared = [c for c in theirs if c["id"] == cal["id"]]
    assert len(shared) == 1
    assert shared[0]["access_role"] == "view"
    assert shared[0]["owner"]["email"] == alice.user["email"]
    assert shared[0]["is_default"] is False
    # The recipient is told.
    note = db.scalar(select(Notification).where(Notification.user_id == bob.user["id"]))
    assert note.type.value == "calendar_shared" and cal["name"] in note.title


def test_view_role_sees_details_but_cannot_change(make_user):
    alice, bob = make_user(), make_user()
    cal, _ = _share(alice, bob, "view")
    start = future(30)
    ev = make_event(alice, start=start, title="Board meeting", location="Room 1", calendar_id=cal["id"])

    listed = bob.get("/events", params=_window(start)).json()
    assert [e["title"] for e in listed] == ["Board meeting"]
    assert listed[0]["access"] == "view" and listed[0]["location"] == "Room 1"
    assert listed[0]["reminders"] == []  # the owner's reminders stay private
    assert bob.get(f"/events/{ev['id']}").json()["title"] == "Board meeting"

    body = {"title": "x", "start_at": iso(start), "end_at": iso(start + timedelta(hours=1))}
    assert bob.put(f"/events/{ev['id']}", json=body).status_code == 404
    assert bob.delete(f"/events/{ev['id']}").status_code == 404
    assert bob.post("/events", json={**body, "calendar_id": cal["id"]}).status_code == 404
    # ...nor manage the calendar itself.
    assert bob.patch(f"/calendars/{cal['id']}", json={"name": "Mine"}).status_code == 404
    assert bob.get(f"/calendars/{cal['id']}/shares").status_code == 404
    # Shared events show up in search and on the dashboard.
    assert bob.get("/search", params={"q": "board"}).json()["event_total"] == 1


def test_free_busy_role_only_sees_busy_blocks(make_user):
    alice, bob = make_user(), make_user()
    cal, _ = _share(alice, bob, "free_busy")
    start = future(30)
    ev = make_event(alice, start=start, title="Doctor", location="Clinic", calendar_id=cal["id"],
                    attendees=[{"email": "x@example.com"}])
    make_event(alice, start=start + timedelta(hours=3), title="Called off", status="cancelled",
               calendar_id=cal["id"])

    listed = bob.get("/events", params=_window(start)).json()
    assert len(listed) == 1  # cancelled events don't block time
    e = listed[0]
    assert e["title"] == "Busy" and e["access"] == "free_busy"
    assert e["location"] is None and e["description"] is None and e["attendees"] == []
    assert bob.get(f"/events/{ev['id']}").json()["title"] == "Busy"
    # Not searchable and not on the dashboard.
    assert bob.get("/search", params={"q": "doctor"}).json()["event_total"] == 0
    assert bob.get("/calendars/{}/export.ics".format(cal["id"])).status_code == 404


def test_edit_role_can_create_change_and_delete_events(make_user, db):
    alice, bob = make_user(), make_user()
    cal, _ = _share(alice, bob, "edit")
    start = future(30)
    body = {"title": "Added by Bob", "start_at": iso(start), "end_at": iso(start + timedelta(hours=1)),
            "calendar_id": cal["id"], "reminders": [5]}
    r = bob.post("/events", json=body)
    assert r.status_code == 201, r.text
    ev = r.json()
    assert ev["access"] == "edit"
    # Reminders belong to the calendar owner, with the owner's default lead time.
    rows = db.scalars(select(Reminder).where(Reminder.event_id == ev["id"])).all()
    assert [(str(x.user_id), x.minutes_before) for x in rows] == [(alice.user["id"], 10)]
    assert alice.get(f"/events/{ev['id']}").json()["title"] == "Added by Bob"

    r = bob.put(f"/events/{ev['id']}", json={**body, "title": "Renamed", "reminders": []})
    assert r.status_code == 200 and r.json()["title"] == "Renamed"
    rows = db.scalars(select(Reminder).where(Reminder.event_id == ev["id"])).all()
    assert len(rows) == 1  # an editor can't drop the owner's reminders

    # An editor can't use their own category on someone else's calendar.
    my_cat = bob.get("/categories").json()[0]
    assert bob.put(f"/events/{ev['id']}", json={**body, "category_id": my_cat["id"]}).status_code == 404
    assert bob.delete(f"/events/{ev['id']}").status_code == 204
    assert alice.get(f"/events/{ev['id']}").status_code == 404


def test_edit_role_can_edit_one_occurrence(make_user):
    alice, bob = make_user(), make_user()
    cal, _ = _share(alice, bob, "edit")
    start = future(48)
    ev = series(alice, start, "FREQ=DAILY;COUNT=3", calendar_id=cal["id"])
    second = start + timedelta(days=1)
    body = {"title": "Moved", "start_at": iso(second + timedelta(hours=2)),
            "end_at": iso(second + timedelta(hours=3)), "calendar_id": cal["id"]}
    r = bob.put(f"/events/{ev['id']}/occurrences/{key(second)}", params={"scope": "this"}, json=body)
    assert r.status_code == 200, r.text
    titles = [e["title"] for e in alice.get("/events", params=_window(second)).json()]
    assert "Moved" in titles


def test_owner_changes_role_and_revokes(make_user, db):
    alice, bob = make_user(), make_user()
    cal, share = _share(alice, bob, "view")
    r = alice.patch(f"/calendars/{cal['id']}/shares/{share['id']}", json={"role": "edit"})
    assert r.status_code == 200 and r.json()["role"] == "edit"
    assert next(c for c in bob.get("/calendars").json() if c["id"] == cal["id"])["access_role"] == "edit"
    # Sharing again with the same person updates rather than duplicates.
    _share(alice, bob, "free_busy", cal)
    assert len(alice.get(f"/calendars/{cal['id']}/shares").json()) == 1

    assert alice.delete(f"/calendars/{cal['id']}/shares/{share['id']}").status_code == 204
    assert all(c["id"] != cal["id"] for c in bob.get("/calendars").json())
    start = future(30)
    make_event(alice, start=start, calendar_id=cal["id"])
    assert bob.get("/events", params=_window(start)).json() == []


def test_recipient_can_leave_a_shared_calendar(make_user):
    alice, bob = make_user(), make_user()
    cal, _ = _share(alice, bob, "view")
    assert bob.delete(f"/calendars/{cal['id']}/membership").status_code == 204
    assert all(c["id"] != cal["id"] for c in bob.get("/calendars").json())
    assert bob.delete(f"/calendars/{cal['id']}/membership").status_code == 404


def test_share_validation(make_user):
    alice, bob, eve = make_user(), make_user(), make_user()
    cal = alice.get("/calendars").json()[0]
    r = alice.post(f"/calendars/{cal['id']}/shares", json={"email": "nobody@example.com", "role": "view"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "user_not_found"
    r = alice.post(f"/calendars/{cal['id']}/shares", json={"email": alice.user["email"], "role": "view"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "share_with_self"
    assert alice.post(f"/calendars/{cal['id']}/shares", json={"email": bob.user["email"], "role": "admin"}) \
        .status_code == 422
    # Only the owner can share, even with edit access.
    _share(alice, bob, "edit", cal)
    r = bob.post(f"/calendars/{cal['id']}/shares", json={"email": eve.user["email"], "role": "view"})
    assert r.status_code == 404
