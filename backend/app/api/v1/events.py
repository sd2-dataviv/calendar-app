import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession
from app.models.enums import CalendarType, EventStatus
from app.schemas.common import AwareDatetime
from app.schemas.event import EventCreate, EventOut, EventUpdate, OccurrenceScope
from app.services import events as event_service

router = APIRouter(prefix="/events", tags=["events"])

OccurrenceKey = Annotated[str, "Occurrence key: the original start in UTC, YYYYMMDDTHHMMSSZ"]


@router.get("", response_model=list[EventOut])
def list_events(
    user: CurrentUser,
    db: DbSession,
    start: Annotated[AwareDatetime, Query(description="Range start (inclusive), ISO 8601 with offset")],
    end: Annotated[AwareDatetime, Query(description="Range end (exclusive), ISO 8601 with offset")],
    calendar_id: Annotated[list[uuid.UUID] | None, Query()] = None,
    category_id: Annotated[list[uuid.UUID] | None, Query()] = None,
    status_: Annotated[list[EventStatus] | None, Query(alias="status")] = None,
    type: CalendarType | None = None,
):
    """Event instances in [start, end). Recurring series are expanded into occurrences."""
    return event_service.list_events(
        db, user, start, end,
        calendar_ids=calendar_id, category_ids=category_id, calendar_type=type, statuses=status_,
    )


@router.get("/conflicts", response_model=list[EventOut])
def list_conflicts(
    user: CurrentUser,
    db: DbSession,
    start: Annotated[AwareDatetime, Query()],
    end: Annotated[AwareDatetime, Query()],
    exclude: Annotated[
        list[str] | None,
        Query(description="occurrence_id / event id / series id to ignore (the event being edited)"),
    ] = None,
):
    """Timed, non-cancelled events overlapping [start, end). Advisory: saving is never blocked."""
    return event_service.find_conflicts(db, user, start, end, set(exclude or []))


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(data: EventCreate, user: CurrentUser, db: DbSession):
    return event_service.create_event(db, user, data)


@router.get("/{event_id}", response_model=EventOut)
def get_event(event_id: uuid.UUID, user: CurrentUser, db: DbSession):
    """A stored event: a single event, a series master (with its rrule), or an edited occurrence."""
    return event_service.get_event(db, user, event_id)


@router.put("/{event_id}", response_model=EventOut)
def update_event(event_id: uuid.UUID, data: EventUpdate, user: CurrentUser, db: DbSession):
    """Replace a single event, a whole series ("all events"), or one edited occurrence."""
    return event_service.update_event(db, user, event_id, data)


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(event_id: uuid.UUID, user: CurrentUser, db: DbSession):
    """Delete a single event or a whole series (with its edited occurrences)."""
    event_service.delete_event(db, user, event_id)


@router.put("/{event_id}/occurrences/{key}", response_model=EventOut)
def update_occurrence(
    event_id: uuid.UUID,
    key: OccurrenceKey,
    data: EventUpdate,
    user: CurrentUser,
    db: DbSession,
    scope: OccurrenceScope = OccurrenceScope.this,
):
    """Edit one occurrence of a series (`this`) or it and all later ones (`following`)."""
    return event_service.update_occurrence(db, user, event_id, key, data, scope)


@router.delete("/{event_id}/occurrences/{key}", status_code=status.HTTP_204_NO_CONTENT)
def delete_occurrence(
    event_id: uuid.UUID,
    key: OccurrenceKey,
    user: CurrentUser,
    db: DbSession,
    scope: OccurrenceScope = OccurrenceScope.this,
):
    """Delete one occurrence of a series (`this`) or it and all later ones (`following`)."""
    event_service.delete_occurrence(db, user, event_id, key, scope)
