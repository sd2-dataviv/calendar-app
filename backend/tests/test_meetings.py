"""Meet Mind meetings and event invitations.

FakeMeetMind follows Meet Mind's own code (app/api/v1/meetings.py, services/meeting_service.py):
a title is all it takes, only members can read a meeting, and a held meeting can't be reused.
"""
import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.core.config import settings
from app.models import Event, EventAttendee, EventMeeting, Notification
from app.services import assistant, meet_mind
from app.services import platform as platform_service
from app.workers import tasks as worker_tasks
from tests.conftest import API

START = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) + timedelta(days=3)


class FakeMeetMind:
    def __init__(self):
        self.meetings: dict[str, dict] = {}
        self.calls: list[tuple[str, str]] = []
        self.fail: object = None

    def request(self, method, url, headers=None, json=None, timeout=None):
        path = url.removeprefix("http://gateway/api/app-api/meet-mind-ai/call/api/v1")
        assert path != url, url
        assert headers["X-Wfh-App-Key"] == "app-key"
        who = headers["X-Auth-Token"]
        self.calls.append((method, path))
        if isinstance(self.fail, Exception):
            raise self.fail
        if self.fail:
            return httpx.Response(self.fail, json={"error": {"code": "x", "message": "secret detail"}})
        if (method, path) == ("POST", "/meetings"):
            assert set(json) == {"title"} and 1 <= len(json["title"]) <= 200
            n = len(self.meetings)
            m = {
                "id": str(uuid.uuid4()), "title": json["title"], "join_code": f"abc-defg-hi{chr(97 + n)}",
                "status": "scheduled", "time_limit_minutes": 60, "host": who,
            }
            self.meetings[m["id"]] = m
            return httpx.Response(201, json=m)
        m = self.meetings[path.split("/")[2]]
        if m["host"] != who:
            return httpx.Response(404, json={"error": {"code": "not_found", "message": "Meeting not found"}})
        if path.endswith("/end"):
            m["status"] = "ended"
        return httpx.Response(200, json=m)

    @property
    def open(self) -> list[str]:
        return [m["title"] for m in self.meetings.values() if m["status"] == "scheduled"]


class Person:
    """Someone signed in with their platform token, as on WorkflowHub."""

    def __init__(self, client, name):
        self.client, self.name = client, name
        self.email = f"{name}@example.com"
        self.headers = {"Authorization": f"Bearer {name}.platform.token"}

    def req(self, method, path, ok=True, **kw):
        r = self.client.request(method, API + path, headers=self.headers, **kw)
        if ok:
            assert r.status_code < 300, r.text
            return r.json() if r.content else None
        return r

    def create(self, **kw):
        return self.req("POST", "/events", json=body(**kw))

    def events(self, days=30):
        return self.req("GET", "/events", params={
            "start": (START - timedelta(days=2)).isoformat(), "end": (START + timedelta(days=days)).isoformat()})

    def notes(self):
        return [n["title"] for n in self.req("GET", "/notifications")["items"]]


def body(title="Review", start=START, minutes=30, **kw):
    return {"title": title, "start_at": start.isoformat(), "end_at": (start + timedelta(minutes=minutes)).isoformat(),
            "timezone": "Asia/Kolkata", **kw}


def people(*names):
    return [{"email": f"{n}@example.com"} for n in names]


@pytest.fixture
def mm(monkeypatch):
    fake = FakeMeetMind()
    monkeypatch.setattr(settings, "meet_mind_ai_api_url", "http://gateway/api/app-api/meet-mind-ai/call")
    monkeypatch.setattr(settings, "meet_mind_web_url", "https://meet.test")
    monkeypatch.setattr(settings, "wfh_app_key", "app-key")
    monkeypatch.setattr(meet_mind.httpx, "request", fake.request)
    return fake


@pytest.fixture
def person(client, monkeypatch):
    monkeypatch.setattr(settings, "platform_login", True)
    monkeypatch.setattr(settings, "smtp_host", "")

    def verify(token):
        name = token.split(".")[0]
        return platform_service.PlatformIdentity(f"id-{name}", f"{name}@example.com", name.title())

    monkeypatch.setattr(platform_service, "verify_platform_token", verify)

    def make(name, visit=True):
        p = Person(client, name)
        if visit:
            p.req("GET", "/users/me")
        return p

    return make


# --------------------------------------------------------------------------- meeting
def test_event_gets_a_meeting_and_the_invitation_carries_its_link(mm, person):
    alice, bob = person("alice"), person("bob")
    ev = alice.create(video_meeting=True, attendees=people("bob"))
    url = "https://meet.test/m/abc-defg-hia"
    assert ev["meeting"] == {"join_url": url, "join_code": "abc-defg-hia", "time_limit_minutes": 60}
    assert ev["meeting_error"] is None and ev["attendees"][0]["invited_via"] == "app"
    assert next(iter(mm.meetings.values()))["host"] == "alice.platform.token"

    (seen,) = bob.events()
    assert seen["access"] == "invited" and seen["meeting"]["join_url"] == url
    assert seen["organizer"]["full_name"] == "Alice" and seen["my_response"] == "needs_action"
    assert seen["calendar"]["name"] == "Invitation" and seen["reminders"] == []
    (note,) = bob.req("GET", "/notifications")["items"]
    assert note["title"] == "Alice invited you: Review" and url in note["body"] and note["event_id"] == ev["id"]
    assert bob.req("GET", "/dashboard/summary")["upcoming_events"][0]["meeting"]["join_url"] == url


@pytest.mark.parametrize("failure", [httpx.ConnectError("no route"), 500, 403, 302])
def test_event_is_saved_when_meet_mind_fails(mm, person, failure):
    alice, bob = person("alice"), person("bob")
    mm.fail = failure
    ev = alice.create(video_meeting=True, attendees=people("bob"))
    assert ev["video_meeting"] and ev["meeting"] is None
    assert "Meet Mind" in ev["meeting_error"]
    assert ("secret detail" in ev["meeting_error"]) == (failure == 403)  # a refusal's reason helps; a crash's doesn't
    assert bob.notes() == ["Alice invited you: Review"]

    r = alice.req("POST", f"/events/{ev['id']}/meeting", ok=False)
    assert r.status_code == 503 and r.json()["error"]["code"] == "meet_mind_unavailable"  # never 401: it isn't our session
    mm.fail = None
    assert alice.req("POST", f"/events/{ev['id']}/meeting")["meeting"]["join_code"]
    assert bob.notes()[0] == "Meeting link ready: Review"


def test_off_without_a_connection_or_a_platform_session(make_user, monkeypatch, mm):
    user = make_user("local@example.com")
    ev = user.post("/events", json=body(video_meeting=True)).json()
    assert "sign-in" in ev["meeting_error"] and mm.calls == []
    monkeypatch.setattr(settings, "meet_mind_ai_api_url", "")
    assert user.get("/meta").json()["meet_mind_enabled"] is False
    assert "isn't connected" in user.post("/events", json=body(video_meeting=True)).json()["meeting_error"]


def test_plain_events_never_call_meet_mind(mm, person):
    alice = person("alice")
    ev = alice.create()
    alice.req("PUT", f"/events/{ev['id']}", json=body(title="Renamed"))
    alice.req("DELETE", f"/events/{ev['id']}")
    assert mm.calls == []


def test_saving_again_keeps_the_meeting_and_removing_closes_it(mm, person):
    alice = person("alice")
    ev = alice.create(video_meeting=True)
    moved = alice.req("PUT", f"/events/{ev['id']}", json=body(start=START + timedelta(days=1)))  # flag omitted
    assert moved["meeting"] == ev["meeting"] and len(mm.meetings) == 1
    off = alice.req("PUT", f"/events/{ev['id']}", json=body(video_meeting=False))
    assert off["meeting"] is None and mm.open == []

    ev = alice.create(title="Other", video_meeting=True)
    alice.req("DELETE", f"/events/{ev['id']}")
    assert mm.open == []


def test_a_call_in_progress_is_never_ended(mm, person):
    alice = person("alice")
    ev = alice.create(video_meeting=True)
    m = next(iter(mm.meetings.values()))
    m["status"] = "active"
    alice.req("DELETE", f"/events/{ev['id']}")
    assert m["status"] == "active"


def test_moving_an_event_whose_meeting_was_held_makes_a_new_one(mm, person):
    alice = person("alice")
    ev = alice.create(video_meeting=True)
    next(iter(mm.meetings.values()))["status"] = "ended"
    moved = alice.req("PUT", f"/events/{ev['id']}", json=body(start=START + timedelta(days=1)))
    assert moved["meeting"]["join_code"] != ev["meeting"]["join_code"]


# --------------------------------------------------------------------------- series
def test_each_date_of_a_series_has_its_own_meeting(mm, person):
    alice, bob = person("alice"), person("bob")
    series = alice.create(title="Daily", rrule="FREQ=DAILY;COUNT=4", video_meeting=True, attendees=people("bob"))
    first, second, *_ = alice.events()
    assert first["meeting"] and second["meeting"] is None and len(mm.meetings) == 1

    key = second["occurrence_id"].split(":")[1]
    assert alice.req("POST", f"/events/{series['id']}/meeting", ok=False).status_code == 400
    made = alice.req("POST", f"/events/{series['id']}/meeting", params={"occurrence": key})
    assert made["occurrence_id"] == second["occurrence_id"]
    assert made["meeting"]["join_code"] != first["meeting"]["join_code"]
    assert alice.req("POST", f"/events/{series['id']}/meeting", params={"occurrence": key})["meeting"] == made["meeting"]
    assert [bool(e["meeting"]) for e in bob.events()] == [True, True, False, False]
    assert bob.req("GET", f"/events/{series['id']}/occurrences/{key}")["meeting"] == made["meeting"]
    assert bob.req("POST", f"/events/{series['id']}/meeting", ok=False, params={"occurrence": key}).status_code == 404

    # Moving that one date keeps its link; deleting it closes the meeting.
    start = datetime.fromisoformat(second["start_at"]) + timedelta(hours=1)
    edited = alice.req("PUT", f"/events/{series['id']}/occurrences/{key}", json=body(
        title="Daily", start=start, attendees=people("bob")))
    assert edited["meeting"] == made["meeting"]
    alice.req("DELETE", f"/events/{series['id']}/occurrences/{key}")
    assert len(mm.open) == 1 and bob.notes()[0] == "Cancelled: Daily"
    assert len(bob.events()) == 3


def test_single_event_that_starts_repeating_keeps_its_link(mm, person):
    alice = person("alice")
    ev = alice.create(video_meeting=True)
    alice.req("PUT", f"/events/{ev['id']}", json=body(rrule="FREQ=WEEKLY;COUNT=3"))
    assert alice.events()[0]["meeting"] == ev["meeting"] and len(mm.meetings) == 1


def test_following_split_keeps_answers_unless_the_time_changes(mm, person):
    alice, bob = person("alice"), person("bob")
    series = alice.create(title="Daily", rrule="FREQ=DAILY;COUNT=5", attendees=people("bob"))
    bob.req("PUT", f"/events/{series['id']}/response", json={"status": "accepted"})
    third = alice.events()[2]
    key, start = third["occurrence_id"].split(":")[1], datetime.fromisoformat(third["start_at"])
    before = len(bob.notes())
    new = alice.req("PUT", f"/events/{series['id']}/occurrences/{key}", params={"scope": "following"}, json=body(
        title="Renamed", start=start, rrule="FREQ=DAILY;COUNT=5", attendees=people("bob")))
    assert new["attendees"][0]["response_status"] == "accepted" and len(bob.notes()) == before
    assert len(bob.events()) == 5


# --------------------------------------------------------------------------- invitations
def test_answers(mm, person):
    alice, bob, eve = person("alice"), person("bob"), person("eve")
    ev = alice.create(attendees=people("bob"))
    path = f"/events/{ev['id']}/response"
    assert bob.req("PUT", path, json={"status": "accepted"})["my_response"] == "accepted"
    assert alice.notes() == ["Bob accepted: Review"]
    assert eve.req("PUT", path, ok=False, json={"status": "accepted"}).status_code == 404
    assert alice.req("PUT", path, ok=False, json={"status": "accepted"}).status_code == 404
    assert bob.req("PUT", path, ok=False, json={"status": "needs_action"}).status_code == 422

    # The organizer can't answer for bob, and a new time asks him again.
    same = body(attendees=[{"email": bob.email, "response_status": "declined"}])
    assert alice.req("PUT", f"/events/{ev['id']}", json=same)["attendees"][0]["response_status"] == "accepted"
    later = body(start=START + timedelta(hours=2), attendees=people("bob"))
    assert alice.req("PUT", f"/events/{ev['id']}", json=later)["attendees"][0]["response_status"] == "needs_action"
    assert bob.notes()[0] == "Updated: Review"

    # Declined: gone from the calendar, but the mind can be changed.
    bob.req("PUT", path, json={"status": "declined"})
    assert bob.events() == [] and bob.req("GET", f"/events/{ev['id']}")["my_response"] == "declined"
    bob.req("PUT", path, json={"status": "tentative"})
    assert len(bob.events()) == 1


def test_invited_people_can_look_but_not_touch(mm, person):
    alice, bob, eve = person("alice"), person("bob"), person("eve")
    ev = alice.create(attendees=people("bob"))
    for method, path, kw in [
        ("PUT", f"/events/{ev['id']}", {"json": body()}), ("DELETE", f"/events/{ev['id']}", {}),
        ("POST", f"/events/{ev['id']}/meeting", {}),
    ]:
        assert bob.req(method, path, ok=False, **kw).status_code == 404
    assert eve.req("GET", f"/events/{ev['id']}", ok=False).status_code == 404
    assert eve.events() == [] and bob.req("GET", "/calendars") != []
    assert bob.req("GET", "/search", params={"q": "review"})["events"][0]["access"] == "invited"
    assert eve.req("GET", "/search", params={"q": "review"})["events"] == []


def test_invitations_take_up_time(mm, person):
    alice, bob = person("alice"), person("bob")
    ev = alice.create(attendees=people("bob"))
    window = {"start": START.isoformat(), "end": (START + timedelta(minutes=30)).isoformat()}
    assert len(bob.req("GET", "/events/conflicts", params=window)) == 1
    free = {**window, "duration_minutes": 30, "working_hours_only": False}
    assert bob.req("GET", "/availability", params=free)["slots"] == []
    bob.req("PUT", f"/events/{ev['id']}/response", json={"status": "declined"})
    assert bob.req("GET", "/events/conflicts", params=window) == []


def test_cancelling_and_removing_tell_people(mm, person):
    alice, bob, carol = person("alice"), person("bob"), person("carol")
    ev = alice.create(attendees=people("bob", "carol"))
    alice.req("PUT", f"/events/{ev['id']}", json=body(attendees=people("carol")))
    assert bob.notes()[0] == "You're no longer invited: Review" and bob.events() == []
    assert carol.notes() == ["Alice invited you: Review"]
    alice.req("DELETE", f"/events/{ev['id']}")
    assert carol.notes()[0] == "Cancelled: Review"


def test_people_noted_down_earlier_are_not_told_or_shown(mm, person, db):
    alice, bob = person("alice"), person("bob")
    ev = alice.create(attendees=people("bob"))
    row = db.query(EventAttendee).one()
    row.invited_at = row.invited_via = None  # as saved before invitations existed, or imported
    db.query(Notification).delete()
    db.commit()
    assert bob.events() == [] and bob.req("GET", f"/events/{ev['id']}", ok=False).status_code == 404
    alice.req("PUT", f"/events/{ev['id']}", json=body(start=START + timedelta(hours=1), attendees=people("bob")))
    assert bob.notes() == [] and bob.events() == []
    # Adding a meeting is an invitation to everyone on the event.
    alice.req("POST", f"/events/{ev['id']}/meeting")
    assert bob.notes() == ["Alice invited you: Review"] and len(bob.events()) == 1


def test_past_events_invite_nobody(mm, person):
    alice, bob = person("alice"), person("bob")
    ev = alice.create(start=datetime.now(UTC) - timedelta(days=2), video_meeting=True, attendees=people("bob"))
    assert bob.notes() == [] and mm.calls == [] and ev["meeting_error"] is None


def test_invitation_waits_for_someone_who_signs_in_later(mm, person, monkeypatch):
    alice = person("alice")
    ev = alice.create(attendees=people("dave"))
    assert ev["attendees"][0]["invited"] and ev["attendees"][0]["invited_via"] is None
    dave = person("dave")
    assert len(dave.events()) == 1
    (n,) = dave.req("GET", "/notifications")["items"]
    assert n["title"] == "Alice invited you: Review" and n["event_id"] == ev["id"]
    assert alice.req("GET", f"/events/{ev['id']}")["attendees"][0]["invited_via"] == "app"
    # Without platform accounts an address proves nothing, so nothing is left waiting for it.
    monkeypatch.setattr(settings, "platform_login", False)
    ev = alice.create(title="Other", attendees=people("frank"))
    assert not ev["attendees"][0]["invited"]


def test_email_for_people_without_an_account(mm, person, monkeypatch):
    sent = []
    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(worker_tasks.send_invitation_email, "delay", lambda **kw: sent.append(kw))
    alice = person("alice")
    ev = alice.create(video_meeting=True, attendees=people("guest"), location="Room 4")
    assert ev["attendees"][0]["invited_via"] == "email"
    (mail,) = sent
    assert mail["to"] == "guest@example.com" and mail["reply_to"] == "alice@example.com"
    assert ev["meeting"]["join_url"] in mail["text"] and "Room 4" in mail["text"]
    ics = mail["invite_ics"].replace("\r\n ", "")
    assert "SUMMARY:Review" in ics and ev["meeting"]["join_url"] in ics and "VALARM" not in ics
    json.dumps(mail)  # it goes through the broker
    alice.req("DELETE", f"/events/{ev['id']}")
    assert sent[1]["subject"] == "Cancelled: Review" and sent[1]["invite_ics"] is None


def test_shared_free_busy_calendar_plus_invitation_shows_details(mm, person):
    alice, bob = person("alice"), person("bob")
    cal = alice.req("GET", "/calendars")[0]["id"]
    alice.req("POST", f"/calendars/{cal}/shares", json={"email": bob.email, "role": "free_busy"})
    alice.create(title="Private", video_meeting=True)
    alice.create(title="Joint", start=START + timedelta(hours=1), attendees=people("bob"))
    private, joint = bob.events()
    assert private["title"] == "Busy" and private["meeting"] is None and private["video_meeting"] is False
    assert joint["title"] == "Joint" and joint["access"] == "invited"


# --------------------------------------------------------------------------- assistant
def test_assistant_can_draft_a_video_meeting(mm, person, db, monkeypatch):
    from app.models import User

    alice = person("alice")
    user = db.query(User).filter_by(email=alice.email).one()
    args = {"title": "Call", "start": START.isoformat(), "end": (START + timedelta(hours=1)).isoformat(),
            "attendees": ["bob@example.com"], "video_meeting": True}
    _, proposal = assistant.Assistant(db, user).propose_event(args)
    assert proposal["event"]["video_meeting"] is True and mm.calls == []
    assert alice.req("POST", "/events", json=proposal["event"])["meeting"]
    assert "video_meeting" in json.dumps(assistant.available_tools())
    monkeypatch.setattr(settings, "meet_mind_ai_api_url", "")
    assert "video_meeting" not in json.dumps(assistant.available_tools())
    assert assistant.Assistant(db, user).propose_event(args)[1]["event"]["video_meeting"] is False


def test_deleting_an_event_removes_its_meeting_rows(mm, person, db):
    alice = person("alice")
    ev = alice.create(rrule="FREQ=DAILY;COUNT=3", video_meeting=True)
    assert db.query(EventMeeting).count() == 1
    alice.req("DELETE", f"/events/{ev['id']}")
    assert db.query(EventMeeting).count() == 0 and db.query(Event).count() == 0


@pytest.mark.parametrize("answer, shown", [
    (httpx.Response(404, json={"detail": "Application not found."}), 'It said: "Application not found".'),
    (httpx.Response(404, json={"error": {"code": "x", "message": "Not exposed"}}), 'It said: "Not exposed".'),
    (httpx.Response(404, text="<html>nginx</html>"), "shared with your account."),
    (httpx.Response(403, json={"detail": [{"msg": "odd"}]}), "with this account."),
    (httpx.Response(500, json={"detail": "secret"}), "answered with an error (500)."),
])
def test_a_refusal_shows_the_reason_that_was_given(mm, person, monkeypatch, answer, shown):
    monkeypatch.setattr(meet_mind.httpx, "request", lambda *a, **kw: answer)
    ev = person("alice").create(video_meeting=True)
    assert ev["id"] and ev["meeting"] is None and ev["meeting_error"].endswith(shown), ev["meeting_error"]
