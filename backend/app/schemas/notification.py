import uuid
from datetime import datetime

from app.models.enums import NotificationType
from app.schemas.common import ORMModel


class NotificationOut(ORMModel):
    id: uuid.UUID
    type: NotificationType
    title: str
    body: str | None
    event_id: uuid.UUID | None
    task_id: uuid.UUID | None
    occurrence_start_at: datetime | None = None
    read_at: datetime | None
    created_at: datetime
