from datetime import UTC, datetime, timedelta

from tests.test_events import iso


def test_task_crud_and_completion(user):
    due = datetime.now(UTC) + timedelta(days=1)
    t = user.post("/tasks", json={"title": "Write report", "priority": "high", "due_at": iso(due)}).json()
    assert t["status"] == "pending" and t["completed_at"] is None
    done = user.patch(f"/tasks/{t['id']}", json={"status": "completed"}).json()
    assert done["status"] == "completed" and done["completed_at"] is not None
    reopened = user.patch(f"/tasks/{t['id']}", json={"status": "in_progress"}).json()
    assert reopened["completed_at"] is None
    full = user.put(f"/tasks/{t['id']}", json={"title": "Rewritten", "priority": "low"}).json()
    assert full["title"] == "Rewritten" and full["due_at"] is None and full["status"] == "pending"
    assert user.delete(f"/tasks/{t['id']}").status_code == 204
    assert user.get(f"/tasks/{t['id']}").status_code == 404


def test_task_validation(user):
    assert user.post("/tasks", json={"title": ""}).status_code == 422
    assert user.post("/tasks", json={"title": "x", "priority": "urgent"}).status_code == 422


def test_task_filters_and_pagination(user):
    now = datetime.now(UTC)
    for i in range(7):
        user.post(
            "/tasks",
            json={
                "title": f"task {i}",
                "priority": "high" if i % 2 else "low",
                "status": "completed" if i == 0 else "pending",
                "due_at": iso(now + timedelta(days=i)),
            },
        )
    page = user.get("/tasks", params={"limit": 3, "offset": 0}).json()
    assert page["total"] == 7 and len(page["items"]) == 3
    page2 = user.get("/tasks", params={"limit": 3, "offset": 6}).json()
    assert len(page2["items"]) == 1
    # Completed tasks sort last.
    assert page2["items"][0]["title"] == "task 0"

    high = user.get("/tasks", params={"priority": "high"}).json()
    assert high["total"] == 3
    pending = user.get("/tasks", params=[("status", "pending"), ("status", "in_progress")]).json()
    assert pending["total"] == 6
    soon = user.get("/tasks", params={"due_before": iso(now + timedelta(days=2, hours=1))}).json()
    assert {t["title"] for t in soon["items"]} == {"task 0", "task 1", "task 2"}
    assert user.get("/tasks", params={"limit": 0}).status_code == 422
