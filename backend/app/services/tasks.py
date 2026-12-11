import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models import Task, User
from app.models.enums import TaskStatus
from app.repositories import calendars as cal_repo
from app.repositories import tasks as task_repo
from app.schemas.task import TaskCreate, TaskPatch, TaskUpdate
from app.services.reminders import sync_task_reminder


def _apply(db: Session, user: User, task: Task, values: dict) -> None:
    if values.get("calendar_id") is not None:
        cal_repo.get_calendar(db, user.id, values["calendar_id"])  # ownership check
    due_changed = "due_at" in values and values["due_at"] != task.due_at
    for k, v in values.items():
        setattr(task, k, v)
    if task.status == TaskStatus.completed:
        task.completed_at = task.completed_at or datetime.now(UTC)
    else:
        task.completed_at = None
    lead = user.preferences.task_reminder_minutes if user.preferences else 0
    sync_task_reminder(db, task, due_changed=due_changed, lead_minutes=lead)


def create_task(db: Session, user: User, data: TaskCreate) -> Task:
    task = Task(user_id=user.id)
    task.reminders = []
    _apply(db, user, task, data.model_dump())
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


def update_task(db: Session, user: User, task_id: uuid.UUID, data: TaskUpdate) -> Task:
    task = task_repo.get_task(db, user.id, task_id)
    _apply(db, user, task, data.model_dump())
    db.commit()
    db.refresh(task)
    return task


def patch_task(db: Session, user: User, task_id: uuid.UUID, data: TaskPatch) -> Task:
    task = task_repo.get_task(db, user.id, task_id)
    values = data.model_dump(exclude_unset=True)
    # Required fields cannot be nulled via PATCH.
    for key in ("title", "priority", "status"):
        if key in values and values[key] is None:
            values.pop(key)
    _apply(db, user, task, values)
    db.commit()
    db.refresh(task)
    return task


def delete_task(db: Session, user: User, task_id: uuid.UUID) -> None:
    task = task_repo.get_task(db, user.id, task_id)
    db.delete(task)
    db.commit()
