import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession
from app.models.enums import TaskPriority, TaskStatus
from app.repositories import tasks as task_repo
from app.schemas.common import AwareDatetime, Page
from app.schemas.task import TaskCreate, TaskOut, TaskPatch, TaskUpdate
from app.services import tasks as task_service

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_model=Page[TaskOut])
def list_tasks(
    user: CurrentUser,
    db: DbSession,
    status_: Annotated[list[TaskStatus] | None, Query(alias="status")] = None,
    priority: TaskPriority | None = None,
    due_before: AwareDatetime | None = None,
    due_after: AwareDatetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    items, total = task_repo.list_tasks(
        db, user.id,
        status=status_, priority=priority, due_before=due_before, due_after=due_after,
        limit=limit, offset=offset,
    )
    return Page[TaskOut](items=items, total=total, limit=limit, offset=offset)


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(data: TaskCreate, user: CurrentUser, db: DbSession):
    return task_service.create_task(db, user, data)


@router.get("/{task_id}", response_model=TaskOut)
def get_task(task_id: uuid.UUID, user: CurrentUser, db: DbSession):
    return task_repo.get_task(db, user.id, task_id)


@router.put("/{task_id}", response_model=TaskOut)
def update_task(task_id: uuid.UUID, data: TaskUpdate, user: CurrentUser, db: DbSession):
    return task_service.update_task(db, user, task_id, data)


@router.patch("/{task_id}", response_model=TaskOut)
def patch_task(task_id: uuid.UUID, data: TaskPatch, user: CurrentUser, db: DbSession):
    return task_service.patch_task(db, user, task_id, data)


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: uuid.UUID, user: CurrentUser, db: DbSession):
    task_service.delete_task(db, user, task_id)
