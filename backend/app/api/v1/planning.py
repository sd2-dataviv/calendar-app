"""Smart scheduling: free-time finder, analytics and the AI scheduling assistant."""
import json
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.core.errors import UnavailableError
from app.schemas.analytics import AnalyticsOut
from app.schemas.availability import AvailabilityOut
from app.schemas.common import AwareDatetime
from app.services import analytics, availability
from app.services.assistant import Assistant

router = APIRouter()


@router.get("/availability", response_model=AvailabilityOut, tags=["scheduling"])
def find_free_time(
    user: CurrentUser,
    db: DbSession,
    start: Annotated[AwareDatetime, Query()],
    end: Annotated[AwareDatetime, Query(description="At most 31 days after start")],
    duration_minutes: Annotated[int, Query(ge=5, le=720)] = 30,
    with_: Annotated[
        list[str] | None,
        Query(alias="with", max_length=10, description="E-mails of people who shared a calendar with you"),
    ] = None,
    working_hours_only: bool = True,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
):
    """Suggested free slots (and free periods) in your calendar, optionally also free for others."""
    return availability.find_free_time(
        db, user, start, end, duration_minutes,
        with_emails=with_ or [], working_hours_only=working_hours_only, limit=limit,
    )


@router.get("/analytics", response_model=AnalyticsOut, tags=["analytics"])
def analytics_report(
    user: CurrentUser,
    db: DbSession,
    start: Annotated[AwareDatetime, Query()],
    end: Annotated[AwareDatetime, Query(description="At most 366 days after start")],
):
    """Time and productivity report for [start, end), compared with the period before."""
    return analytics.report(db, user, start, end)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=8000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=50)


@router.post(
    "/assistant/chat",
    tags=["assistant"],
    response_class=StreamingResponse,
    responses={200: {"content": {"application/x-ndjson": {}}, "description": "One JSON event per line"}},
)
def assistant_chat(data: ChatRequest, user: CurrentUser, db: DbSession):
    """One assistant turn, streamed as NDJSON progress events (see app.services.assistant)."""
    if not settings.assistant_enabled:
        raise UnavailableError("The assistant isn't set up on this server", code="assistant_disabled")
    bot = Assistant(db, user)
    history = [m.model_dump() for m in data.messages]

    def events():
        for event in bot.run(history):
            yield json.dumps(event, default=str) + "\n"

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
