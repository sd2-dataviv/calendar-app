import uuid

from fastapi import APIRouter, status
from sqlalchemy import func, select, update

from app.api.deps import CurrentUser, DbSession
from app.core.errors import AppError
from app.models import Calendar, Task
from app.repositories import calendars as repo
from app.schemas.calendar import (
    CalendarCreate,
    CalendarOut,
    CalendarUpdate,
    CategoryCreate,
    CategoryOut,
    CategoryUpdate,
)

router = APIRouter(tags=["calendars"])


@router.get("/calendars", response_model=list[CalendarOut])
def list_calendars(user: CurrentUser, db: DbSession):
    return repo.list_calendars(db, user.id)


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
