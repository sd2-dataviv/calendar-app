from pydantic import BaseModel

from app.schemas.event import EventOut
from app.schemas.task import TaskOut


class DashboardSummary(BaseModel):
    timezone: str
    today_events: list[EventOut]
    upcoming_events: list[EventOut]
    overdue_tasks: list[TaskOut]
    due_today_tasks: list[TaskOut]
    open_task_count: int
    unread_notifications: int


class SearchResults(BaseModel):
    query: str
    events: list[EventOut]
    tasks: list[TaskOut]
    event_total: int = 0
    task_total: int = 0
