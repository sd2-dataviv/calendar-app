import uuid
from datetime import datetime

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models import Task
from app.models.enums import TaskPriority, TaskStatus


def get_task(db: Session, user_id: uuid.UUID, task_id: uuid.UUID) -> Task:
    task = db.scalar(select(Task).where(Task.id == task_id, Task.user_id == user_id))
    if task is None:
        raise NotFoundError("Task not found")
    return task


_priority_rank = case(
    (Task.priority == TaskPriority.high, 0),
    (Task.priority == TaskPriority.medium, 1),
    else_=2,
)


def list_tasks(
    db: Session,
    user_id: uuid.UUID,
    *,
    status: list[TaskStatus] | None = None,
    priority: TaskPriority | None = None,
    due_before: datetime | None = None,
    due_after: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Task], int]:
    stmt = select(Task).where(Task.user_id == user_id)
    if status:
        stmt = stmt.where(Task.status.in_(status))
    if priority:
        stmt = stmt.where(Task.priority == priority)
    if due_before:
        stmt = stmt.where(Task.due_at < due_before)
    if due_after:
        stmt = stmt.where(Task.due_at >= due_after)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    stmt = (
        stmt.order_by(
            case((Task.status == TaskStatus.completed, 1), else_=0),
            Task.due_at.asc().nulls_last(),
            _priority_rank,
            Task.created_at.desc(),
        )
        .limit(limit)
        .offset(offset)
    )
    return list(db.scalars(stmt)), total
