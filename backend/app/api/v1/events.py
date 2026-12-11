import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession
from app.models.enums import CalendarType
from app.repositories import events as event_repo
from app.schemas.common import AwareDatetime
from app.schemas.event import EventCreate, EventOut, EventUpdate
from app.services import events as event_service

router = APIRouter(prefix="/events", tags=["events"])


@router.get("", response_model=list[EventOut])
def list_events(
    user: CurrentUser,
    db: DbSession,
    start: Annotated[AwareDatetime, Query(description="Range start (inclusive), ISO 8601 with offset")],
    end: Annotated[AwareDatetime, Query(description="Range end (exclusive), ISO 8601 with offset")],
    calendar_id: Annotated[list[uuid.UUID] | None, Query()] = None,
    category_id: uuid.UUID | None = None,
    type: CalendarType | None = None,
):
    return event_service.list_events(
        db, user, start, end,
        calendar_ids=calendar_id, category_id=category_id, calendar_type=type,
    )


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(data: EventCreate, user: CurrentUser, db: DbSession):
    return event_service.create_event(db, user, data)


@router.get("/{event_id}", response_model=EventOut)
def get_event(event_id: uuid.UUID, user: CurrentUser, db: DbSession):
    return event_repo.get_event(db, user.id, event_id)


@router.put("/{event_id}", response_model=EventOut)
def update_event(event_id: uuid.UUID, data: EventUpdate, user: CurrentUser, db: DbSession):
    return event_service.update_event(db, user, event_id, data)


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(event_id: uuid.UUID, user: CurrentUser, db: DbSession):
    event_service.delete_event(db, user, event_id)
