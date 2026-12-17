import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from sqlalchemy import text

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.models.enums import EventStatus, TaskPriority, TaskStatus
from app.schemas.common import AwareDatetime
from app.schemas.dashboard import DashboardSummary, SearchResults
from app.services import dashboard as dashboard_service
from app.services import search as search_service

router = APIRouter()


@router.get("/health", tags=["health"])
def health(db: DbSession) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@router.get("/meta", tags=["health"])
def meta() -> dict[str, bool]:
    """Server capabilities the UI adapts to."""
    return {
        "email_enabled": settings.email_enabled,
        "assistant_enabled": settings.assistant_enabled,
        "platform_login": settings.platform_login,
        "meet_mind_enabled": settings.meet_mind_enabled,
    }


@router.get("/dashboard/summary", response_model=DashboardSummary, tags=["dashboard"])
def dashboard_summary(user: CurrentUser, db: DbSession):
    return dashboard_service.get_summary(db, user)


@router.get("/search", response_model=SearchResults, tags=["search"])
def search(
    user: CurrentUser,
    db: DbSession,
    q: Annotated[str, Query(max_length=100, description="Text in title, description or location")] = "",
    start: Annotated[AwareDatetime | None, Query(description="Events ending / tasks due at or after")] = None,
    end: Annotated[AwareDatetime | None, Query(description="Events starting / tasks due before")] = None,
    calendar_id: Annotated[list[uuid.UUID] | None, Query()] = None,
    category_id: Annotated[list[uuid.UUID] | None, Query()] = None,
    event_status: Annotated[list[EventStatus] | None, Query()] = None,
    task_status: Annotated[list[TaskStatus] | None, Query()] = None,
    priority: Annotated[list[TaskPriority] | None, Query()] = None,
    attendee: Annotated[str, Query(max_length=320, description="Attendee e-mail contains")] = "",
    types: Annotated[list[Literal["events", "tasks"]] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Search events and tasks. Needs a term or at least one filter.

    With both `start` and `end`, recurring events are expanded into matching occurrences.
    """
    kinds = set(types or ["events", "tasks"])
    filters = search_service.SearchFilters(
        q=q, start=start, end=end,
        calendar_ids=calendar_id or [], category_ids=category_id or [],
        event_statuses=event_status or [], task_statuses=task_status or [], priorities=priority or [],
        attendee=attendee, include_events="events" in kinds, include_tasks="tasks" in kinds,
        limit=limit, offset=offset,
    )
    return search_service.search(db, user, filters)
