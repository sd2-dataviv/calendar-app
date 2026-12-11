import uuid

from fastapi import APIRouter, File, Response, UploadFile, status
from sqlalchemy import func, select, update

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.core.errors import AppError
from app.models import Calendar, Task
from app.repositories import calendars as repo
from app.repositories.calendars import Access
from app.schemas.calendar import (
    CalendarCreate,
    CalendarOut,
    CalendarUpdate,
    CategoryCreate,
    CategoryOut,
    CategoryUpdate,
    ShareCreate,
    ShareOut,
    ShareUpdate,
)
from app.schemas.event import ImportResult
from app.services import ics as ics_service
from app.services import sharing

router = APIRouter(tags=["calendars"])


@router.get("/calendars", response_model=list[CalendarOut])
def list_calendars(user: CurrentUser, db: DbSession):
    """The user's own calendars, then calendars other people shared with them (see `access_role`)."""
    return sharing.list_calendars(db, user)


@router.post("/calendars", response_model=CalendarOut, status_code=status.HTTP_201_CREATED)
def create_calendar(data: CalendarCreate, user: CurrentUser, db: DbSession):
    count = db.scalar(select(func.count()).select_from(Calendar).where(Calendar.user_id == user.id))
    if count and count >= 50:
        raise AppError("Calendar limit reached", code="limit_reached")
    cal = Calendar(user_id=user.id, **data.model_dump())
    db.add(cal)
    db.commit()
    db.refresh(cal)
    return cal


def _ics_response(content: bytes, name: str) -> Response:
    return Response(
        content=content,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{ics_service.export_filename(name)}"'},
    )


@router.get("/calendars/export.ics", response_class=Response, responses={200: {"content": {"text/calendar": {}}}})
def export_all_calendars(user: CurrentUser, db: DbSession):
    """All of the user's calendars as one iCalendar file."""
    return _ics_response(ics_service.export_calendars(db, repo.list_calendars(db, user.id), "My Calendar"), "My Calendar")


@router.get(
    "/calendars/{calendar_id}/export.ics",
    response_class=Response,
    responses={200: {"content": {"text/calendar": {}}}},
)
def export_calendar(calendar_id: uuid.UUID, user: CurrentUser, db: DbSession):
    """One calendar as an iCalendar (.ics) file. Works for calendars shared with you to view or edit."""
    cal = repo.get_calendar(db, user.id, calendar_id, Access.view)
    return _ics_response(ics_service.export_calendars(db, [cal], cal.name), cal.name)


@router.post("/calendars/{calendar_id}/import", response_model=ImportResult)
def import_calendar(
    calendar_id: uuid.UUID, user: CurrentUser, db: DbSession, file: UploadFile = File(...)
):
    """Import an .ics file into this calendar. Events are matched by UID, so re-importing updates them."""
    cal = repo.get_calendar(db, user.id, calendar_id)
    content = file.file.read(settings.ics_max_bytes + 1)  # sync endpoint: runs in the threadpool
    return ics_service.import_ics(db, user, cal, content)


@router.patch("/calendars/{calendar_id}", response_model=CalendarOut)
def update_calendar(calendar_id: uuid.UUID, data: CalendarUpdate, user: CurrentUser, db: DbSession):
    cal = repo.get_calendar(db, user.id, calendar_id)
    for k, v in data.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(cal, k, v)
    db.commit()
    db.refresh(cal)
    return cal


@router.delete("/calendars/{calendar_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_calendar(calendar_id: uuid.UUID, user: CurrentUser, db: DbSession):
    cal = repo.get_calendar(db, user.id, calendar_id)
    if cal.is_default:
        raise AppError("The default calendar cannot be deleted", code="default_calendar")
    db.execute(update(Task).where(Task.calendar_id == cal.id).values(calendar_id=None))
    db.delete(cal)  # events cascade
    db.commit()


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(user: CurrentUser, db: DbSession):
    return repo.list_categories(db, user.id)


@router.post("/categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(data: CategoryCreate, user: CurrentUser, db: DbSession):
    from app.models import EventCategory

    cat = EventCategory(user_id=user.id, **data.model_dump())
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return cat


@router.patch("/categories/{category_id}", response_model=CategoryOut)
def update_category(category_id: uuid.UUID, data: CategoryUpdate, user: CurrentUser, db: DbSession):
    cat = repo.get_category(db, user.id, category_id)
    for k, v in data.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(cat, k, v)
    db.commit()
    db.refresh(cat)
    return cat


@router.delete("/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: uuid.UUID, user: CurrentUser, db: DbSession):
    cat = repo.get_category(db, user.id, category_id)
    db.delete(cat)  # events.category_id is SET NULL
    db.commit()


# ---------------------------------------------------------------------------
# Sharing
# ---------------------------------------------------------------------------
@router.get("/calendars/{calendar_id}/shares", response_model=list[ShareOut], tags=["sharing"])
def list_shares(calendar_id: uuid.UUID, user: CurrentUser, db: DbSession):
    """People this calendar is shared with (owner only)."""
    return sharing.list_shares(db, user, calendar_id)


@router.post(
    "/calendars/{calendar_id}/shares", response_model=ShareOut, status_code=status.HTTP_201_CREATED, tags=["sharing"]
)
def add_share(calendar_id: uuid.UUID, data: ShareCreate, user: CurrentUser, db: DbSession):
    """Share with a registered user by e-mail as free/busy, view or edit. Sharing again changes the role."""
    return sharing.add_share(db, user, calendar_id, data.email, data.role)


@router.patch("/calendars/{calendar_id}/shares/{share_id}", response_model=ShareOut, tags=["sharing"])
def update_share(calendar_id: uuid.UUID, share_id: uuid.UUID, data: ShareUpdate, user: CurrentUser, db: DbSession):
    return sharing.update_share(db, user, calendar_id, share_id, data.role)


@router.delete(
    "/calendars/{calendar_id}/shares/{share_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["sharing"]
)
def remove_share(calendar_id: uuid.UUID, share_id: uuid.UUID, user: CurrentUser, db: DbSession):
    """Revoke someone's access."""
    sharing.remove_share(db, user, calendar_id, share_id)


@router.delete("/calendars/{calendar_id}/membership", status_code=status.HTTP_204_NO_CONTENT, tags=["sharing"])
def leave_calendar(calendar_id: uuid.UUID, user: CurrentUser, db: DbSession):
    """Remove a calendar someone shared with you from your list."""
    sharing.leave_calendar(db, user, calendar_id)
