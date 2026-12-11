import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import TaskPriority, TaskStatus
from app.schemas.common import AwareDatetime, NonBlankStr, ORMModel


class TaskBase(BaseModel):
    title: NonBlankStr = Field(max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    due_at: AwareDatetime | None = None
    priority: TaskPriority = TaskPriority.medium
    status: TaskStatus = TaskStatus.pending
    calendar_id: uuid.UUID | None = None


class TaskCreate(TaskBase):
    pass


class TaskUpdate(TaskBase):
    """Full replacement (PUT)."""


class TaskPatch(BaseModel):
    title: NonBlankStr | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    due_at: AwareDatetime | None = None
    priority: TaskPriority | None = None
    status: TaskStatus | None = None
    calendar_id: uuid.UUID | None = None


class TaskOut(ORMModel):
    id: uuid.UUID
    title: str
    description: str | None
    due_at: datetime | None
    priority: TaskPriority
    status: TaskStatus
    calendar_id: uuid.UUID | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
