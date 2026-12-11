import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.repositories import notifications as repo
from app.schemas.common import Page
from app.schemas.notification import NotificationOut

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=Page[NotificationOut])
def list_notifications(
    user: CurrentUser,
    db: DbSession,
    unread: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    items, total = repo.list_notifications(db, user.id, unread=unread, limit=limit, offset=offset)
    return Page[NotificationOut](items=items, total=total, limit=limit, offset=offset)


@router.get("/unread-count")
def unread_count(user: CurrentUser, db: DbSession) -> dict[str, int]:
    return {"count": repo.count_unread(db, user.id)}


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_read(notification_id: uuid.UUID, user: CurrentUser, db: DbSession):
    n = repo.get_notification(db, user.id, notification_id)
    if n.read_at is None:
        n.read_at = datetime.now(UTC)
        db.commit()
        db.refresh(n)
    return n


@router.post("/read-all")
def mark_all_read(user: CurrentUser, db: DbSession) -> dict[str, int]:
    updated = repo.mark_all_read(db, user.id)
    db.commit()
    return {"updated": updated}
