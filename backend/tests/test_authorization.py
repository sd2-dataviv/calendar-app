from datetime import UTC, datetime, timedelta

from tests.test_events import iso, make_event


def test_users_cannot_access_each_others_resources(make_user):
    alice, bob = make_user(), make_user()
    ev = make_event(alice)
    task = alice.post("/tasks", json={"title": "secret"}).json()
    cal = alice.get("/calendars").json()[0]
    cat = alice.get("/categories").json()[0]

    assert bob.get(f"/events/{ev['id']}").status_code == 404
    start = datetime.now(UTC) + timedelta(days=1)
    body = {"title": "hijack", "start_at": iso(start), "end_at": iso(start + timedelta(hours=1))}
    assert bob.put(f"/events/{ev['id']}", json=body).status_code == 404
    assert bob.delete(f"/events/{ev['id']}").status_code == 404

    assert bob.get(f"/tasks/{task['id']}").status_code == 404
    assert bob.patch(f"/tasks/{task['id']}", json={"status": "completed"}).status_code == 404
    assert bob.delete(f"/tasks/{task['id']}").status_code == 404

    assert bob.patch(f"/calendars/{cal['id']}", json={"name": "x"}).status_code == 404
    assert bob.delete(f"/categories/{cat['id']}").status_code == 404

    # Cannot attach own event / task to someone else's calendar or category.
    assert bob.post("/events", json={**body, "calendar_id": cal["id"]}).status_code == 404
    assert bob.post("/events", json={**body, "category_id": cat["id"]}).status_code == 404
    assert bob.post("/tasks", json={"title": "t", "calendar_id": cal["id"]}).status_code == 404

    # Listing and search only return own data.
    params = {"start": iso(start - timedelta(days=2)), "end": iso(start + timedelta(days=2))}
    assert bob.get("/events", params=params).json() == []
    assert bob.get("/tasks").json()["total"] == 0
    s = bob.get("/search", params={"q": "secret"}).json()
    assert s["events"] == [] and s["tasks"] == []

    # Alice's data is untouched.
    assert alice.get(f"/events/{ev['id']}").status_code == 200
    assert alice.get(f"/tasks/{task['id']}").json()["status"] == "pending"


def test_notifications_are_private(make_user, db):
    from app.models import Notification
    from app.models.enums import NotificationType

    alice, bob = make_user(), make_user()
    n = Notification(user_id=alice.user["id"], type=NotificationType.system, title="hi")
    db.add(n)
    db.commit()
    assert bob.post(f"/notifications/{n.id}/read").status_code == 404
    assert bob.get("/notifications").json()["total"] == 0
    assert alice.get("/notifications").json()["total"] == 1
