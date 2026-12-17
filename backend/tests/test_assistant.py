"""Scheduling assistant: the tool loop, run against a scripted fake model."""
import json
from datetime import timedelta

from app.models import User
from app.services import assistant as assistant_module
from app.services.assistant import Assistant
from app.services.llm import LLMError
from tests.test_events import iso, make_event
from tests.test_scheduling import at, next_monday
from tests.test_sharing import _share


class FakeModel:
    """Replays one scripted reply per model turn and records what it was sent."""

    def __init__(self, *replies: dict):
        self.replies = list(replies)
        self.forced: list[bool] = []
        self.calls: list[tuple[list[dict], list | None]] = []

    def __call__(self, messages, tools=None, *, must_call=False):
        self.forced.append(must_call)
        self.calls.append(([dict(m) for m in messages], tools))
        reply = self.replies.pop(0)
        if "content" in reply:
            for word in reply["content"].split(" "):
                yield {"content": word + " "}
        if reply.get("tools"):
            yield {"tool_calls": reply["tools"]}


def call(name, **args):
    return {"id": f"call_{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def _run(db, api_user, model, text="Find me an hour on Monday"):
    bot = Assistant(db, db.get(User, api_user.user["id"]), chat=model)
    return list(bot.run([{"role": "user", "content": text}]))


def test_finds_time_and_drafts_an_event(user, db):
    mon = next_monday()
    make_event(user, start=at(mon, 9), end_at=iso(at(mon, 11)), title="Standup")
    model = FakeModel(
        {"tools": [call("find_free_time", start=iso(mon), end=iso(mon + timedelta(days=1)), duration_minutes=60)]},
        {"tools": [call("propose_event", title="Focus block", start=iso(at(mon, 11)), end=iso(at(mon, 12)))]},
        {"content": "I've drafted Focus block for Monday at 11:00."},
    )
    events = _run(db, user, model)
    kinds = [e["type"] for e in events]
    assert kinds.count("tool") == 2 and kinds[-1] == "message"
    assert events[-1]["content"] == "I've drafted Focus block for Monday at 11:00."

    # The free-time result went back to the model.
    tool_msgs = [m for m in model.calls[1][0] if m["role"] == "tool"]
    assert tool_msgs[0]["tool_call_id"] == "call_find_free_time"
    slots = json.loads(tool_msgs[0]["content"])["slots"]
    assert slots[0]["start"].startswith(at(mon, 11).date().isoformat() + "T11:00")

    proposal = next(e["proposal"] for e in events if e["type"] == "proposal")
    assert proposal["kind"] == "create_event" and proposal["conflicts"] == []
    assert proposal["event"]["title"] == "Focus block"
    assert proposal["event"]["calendar_id"] == user.get("/calendars").json()[0]["id"]
    # Nothing was written: the user confirms the card through the normal API.
    assert user.post("/events", json=proposal["event"]).status_code == 201

    # The briefing travels in the user's message: the INSTAVIV LLM drops system messages.
    (first,) = model.calls[0][0]
    assert first["role"] == "user" and first["content"].endswith("Find me an hour on Monday")
    assert "UTC" in first["content"] and "Personal (default)" in first["content"]
    assert model.calls[0][1] == assistant_module.available_tools()


def test_briefing_spells_out_the_week_and_month(user, db, monkeypatch):
    from datetime import UTC, datetime

    monkeypatch.setattr(assistant_module, "utcnow", lambda: datetime(2026, 12, 16, 10, tzinfo=UTC))  # a Wednesday
    bot = Assistant(db, db.get(User, user.user["id"]))
    text = bot.briefing()
    assert "This week is 2026-12-13T00:00:00+00:00 to 2026-12-20T00:00:00+00:00" in text  # Sunday start
    assert "This month is 2026-12-01T00:00:00+00:00 to 2027-01-01T00:00:00+00:00" in text
    bot.user.preferences.week_start = 1
    assert "This week is 2026-12-14T00:00:00+00:00 to 2026-12-21T00:00:00+00:00" in bot.briefing()


def test_repeating_draft_starts_on_a_matching_day(user, db):
    mon = next_monday()
    saturday = at(mon, 10) - timedelta(days=2)
    model = FakeModel(
        {"tools": [call("propose_event", title="Team sync", start=iso(saturday),
                        end=iso(saturday + timedelta(minutes=30)), recurrence="FREQ=WEEKLY;BYDAY=MO")]},
        {"content": ""},
    )
    events = _run(db, user, model, "Every Monday at 10am: team sync")
    proposal = next(e["proposal"] for e in events if e["type"] == "proposal")
    assert proposal["when"].startswith("Mon ") and "10:00 AM – 10:30 AM" in proposal["when"]
    # What gets saved is what the card says.
    saved = user.post("/events", json=proposal["event"]).json()
    assert saved["start_at"].startswith(at(mon, 10).strftime("%Y-%m-%dT%H:%M"))
    # A card without closing words from the model still gets a useful answer.
    assert "drafted" in events[-1]["content"]


def test_draft_reports_conflicts_and_bad_arguments(user, db):
    mon = next_monday()
    make_event(user, start=at(mon, 10), title="Busy thing")
    model = FakeModel(
        {"tools": [call("propose_event", title="Clash", start="next monday", end=iso(at(mon, 11)))]},
        {"tools": [call("propose_event", title="Clash", start=iso(at(mon, 10, 30)), end=iso(at(mon, 11, 30)))]},
        {"content": "Drafted, but it overlaps Busy thing."},
    )
    events = _run(db, user, model)
    first_result = json.loads([m for m in model.calls[1][0] if m["role"] == "tool"][0]["content"])
    assert "not a valid ISO 8601" in first_result["error"]
    proposal = next(e["proposal"] for e in events if e["type"] == "proposal")
    assert [c["title"] for c in proposal["conflicts"]] == ["Busy thing"]


def test_reschedule_proposal_and_read_only_calendars(make_user, db):
    me, bob = make_user(), make_user()
    cal, _ = _share(bob, me, "view")
    mon = next_monday()
    mine = make_event(me, start=at(mon, 9), title="1:1")
    theirs = make_event(bob, start=at(mon, 14), title="Bob's", calendar_id=cal["id"])
    model = FakeModel(
        {"tools": [
            call("propose_reschedule", occurrence_id=mine["occurrence_id"], new_start=iso(at(mon, 15))),
            call("propose_reschedule", occurrence_id=theirs["occurrence_id"], new_start=iso(at(mon, 16))),
        ]},
        {"content": "Done."},
    )
    events = _run(db, me, model)
    proposals = [e["proposal"] for e in events if e["type"] == "proposal"]
    assert len(proposals) == 1
    p = proposals[0]
    assert p["kind"] == "reschedule_event" and p["target"]["id"] == mine["id"]
    assert p["end_at"].startswith(at(mon, 16).isoformat()[:16])  # duration kept
    results = [json.loads(m["content"]) for m in model.calls[1][0] if m["role"] == "tool"]
    assert "read-only" in results[1]["error"]


def test_task_and_listing_tools(user, db):
    mon = next_monday()
    make_event(user, start=at(mon, 9), title="Planning", location="HQ")
    user.post("/tasks", json={"title": "Write notes", "priority": "high"})
    model = FakeModel(
        {"tools": [
            call("get_events", start=iso(mon), end=iso(mon + timedelta(days=1)), query="plan"),
            call("get_tasks"),
            call("propose_task", title="Send summary", priority="urgent"),
        ]},
        {"content": "Here you go."},
    )
    events = _run(db, user, model)
    results = [json.loads(m["content"]) for m in model.calls[1][0] if m["role"] == "tool"]
    assert [e["title"] for e in results[0]["events"]] == ["Planning"]
    assert results[0]["events"][0]["location"] == "HQ"
    assert [t["title"] for t in results[1]["tasks"]] == ["Write notes"]
    task = next(e["proposal"] for e in events if e["type"] == "proposal")
    assert task["kind"] == "create_task" and task["task"]["priority"] == "medium"


def test_step_budget_forces_an_answer(user, db, monkeypatch):
    monkeypatch.setattr(assistant_module.settings, "assistant_max_steps", 2)
    loop = {"tools": [call("get_tasks")]}
    model = FakeModel(loop, loop, {"content": "Here's what I found."})
    events = _run(db, user, model)
    assert events[-1]["type"] == "message"
    assert model.calls[2][1] is None  # the last turn gets no tools


def test_endless_lookups_still_end_with_an_answer(user, db, monkeypatch):
    """The model repeats a lookup, and even calls a tool in the last turn, where it is offered none."""
    monkeypatch.setattr(assistant_module.settings, "assistant_max_steps", 2)
    loop = {"tools": [call("get_tasks")]}
    model = FakeModel(loop, loop, loop)
    events = _run(db, user, model)
    assert events[-1]["type"] == "message" and events[-1]["content"]
    assert sum(e["type"] == "tool" for e in events) == 2
    results = [json.loads(m["content"]) for m in model.calls[2][0] if m["role"] == "tool"]
    assert "tasks" in results[0] and "already made this exact call" in results[1]["note"]


def test_claiming_an_undrafted_event_is_corrected_once(user, db):
    mon = next_monday()
    draft = {"tools": [call("propose_event", title="Lunch", start=iso(at(mon, 13)), end=iso(at(mon, 14)))]}
    model = FakeModel({"content": "I drafted a lunch for Monday."}, draft, {"content": "I've drafted Lunch."})
    events = _run(db, user, model, "Book lunch on Monday at 1pm")
    assert "nothing has been drafted" in model.calls[1][0][-1]["content"]
    assert not any("I drafted a lunch" in str(m["content"]) for m in model.calls[1][0])
    assert model.forced == [False, True, False]
    assert sum(e["type"] == "proposal" for e in events) == 1
    assert [e["content"] for e in events if e["type"] == "message"] == ["I've drafted Lunch."]

    # Still claiming it: the user is told the truth, and there's no loop.
    model = FakeModel({"content": "I've booked it."}, {"content": "I've booked it."})
    events = _run(db, user, model)
    assert "couldn't prepare that draft" in events[-1]["content"] and len(model.calls) == 2
    # An offer is not a claim.
    model = FakeModel({"content": "You're free at 1. Would you like me to draft it?"})
    assert _run(db, user, model)[-1]["type"] == "message" and len(model.calls) == 1


def test_model_errors_become_an_error_event(user, db):
    def broken(messages, tools=None):
        raise LLMError("down", 402)
        yield  # pragma: no cover

    events = _run(db, user, broken)
    assert events[-1]["type"] == "error" and "credits" in events[-1]["message"]


def test_chat_endpoint_streams_ndjson(user, monkeypatch):
    monkeypatch.setattr(assistant_module.settings, "llm_api_key", "test-key")
    monkeypatch.setattr(assistant_module, "chat_stream", FakeModel({"content": "Hello there"}))
    r = user.post("/assistant/chat", json={"messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/x-ndjson")
    lines = [json.loads(x) for x in r.text.splitlines()]
    assert lines[0] == {"type": "step"}
    assert lines[-1] == {"type": "message", "content": "Hello there"}
    assert "".join(x["content"] for x in lines if x["type"] == "delta").strip() == "Hello there"


def test_chat_endpoint_disabled(user, monkeypatch):
    monkeypatch.setattr(assistant_module.settings, "llm_api_key", "")
    r = user.post("/assistant/chat", json={"messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 503 and r.json()["error"]["code"] == "assistant_disabled"
    assert user.client.get("/api/v1/meta").json()["assistant_enabled"] is False
