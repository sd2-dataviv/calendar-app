from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import text

from app.api.deps import CurrentUser, DbSession
from app.schemas.dashboard import DashboardSummary, SearchResults
from app.services import dashboard as dashboard_service
from app.services import search as search_service

router = APIRouter()


@router.get("/health", tags=["health"])
def health(db: DbSession) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@router.get("/dashboard/summary", response_model=DashboardSummary, tags=["dashboard"])
def dashboard_summary(user: CurrentUser, db: DbSession):
    return dashboard_service.get_summary(db, user)


@router.get("/search", response_model=SearchResults, tags=["search"])
def search(
    user: CurrentUser,
    db: DbSession,
    q: Annotated[str, Query(min_length=1, max_length=100)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
):
    events, tasks = search_service.search(db, user, q, limit)
    return SearchResults(query=q, events=events, tasks=tasks)
