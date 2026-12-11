"""Sharing calendars with other registered users."""
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError
from app.models import Calendar, CalendarShare, Notification, User
from app.models.enums import NotificationType, ShareRole
from app.repositories import calendars as cal_repo
from app.schemas.calendar import CalendarOut, CalendarOwner, ShareOut
from app.services.notify import queue_email

ROLE_TEXT = {
    ShareRole.free_busy: "see when you're busy",
    ShareRole.view: "see event details",
    ShareRole.edit: "make changes to events",
}
MAX_SHARES_PER_CALENDAR = 100


def _owner_out(u: User) -> CalendarOwner:
    return CalendarOwner(id=u.id, full_name=u.full_name, email=u.email)


def list_calendars(db: Session, user: User) -> list[CalendarOut]:
    """Own calendars (with how many people each is shared with), then calendars shared with the user."""
    own = cal_repo.list_calendars(db, user.id)
    counts = dict(
        db.execute(
            select(CalendarShare.calendar_id, func.count())
            .where(CalendarShare.calendar_id.in_([c.id for c in own]))
            .group_by(CalendarShare.calendar_id)
        ).all()
    ) if own else {}
    out = [CalendarOut.model_validate(c).model_copy(update={"share_count": counts.get(c.id, 0)}) for c in own]
    shared = cal_repo.list_shared_with(db, user.id)
    owners = {u.id: u for u in db.scalars(select(User).where(User.id.in_({c.user_id for c, _ in shared})))} \
        if shared else {}
    for cal, share in shared:
        out.append(
            CalendarOut.model_validate(cal).model_copy(
                update={"access_role": share.role.value, "owner": _owner_out(owners[cal.user_id]), "is_default": False}
            )
        )
    return out


def _share_out(share: CalendarShare) -> ShareOut:
    return ShareOut(
        id=share.id, calendar_id=share.calendar_id, role=share.role, user=_owner_out(share.user),
        created_at=share.created_at,
    )


def list_shares(db: Session, owner: User, calendar_id: uuid.UUID) -> list[ShareOut]:
    cal = cal_repo.get_calendar(db, owner.id, calendar_id)
    rows = db.scalars(
        select(CalendarShare).where(CalendarShare.calendar_id == cal.id).order_by(CalendarShare.created_at)
    )
    return [_share_out(s) for s in rows]


def _notify_shared(db: Session, owner: User, cal: Calendar, recipient: User, role: ShareRole, *, changed: bool):
    verb = "changed your access to" if changed else "shared"
    title = (
        f"{owner.full_name} {verb} “{cal.name}”" if changed else f"{owner.full_name} shared “{cal.name}” with you"
    )
    n = Notification(
        user_id=recipient.id,
        type=NotificationType.calendar_shared,
        title=title,
        body=f"You can {ROLE_TEXT[role]}.",
        calendar_id=cal.id,
    )
    db.add(n)
    db.flush()
    queue_email(db, n)


def add_share(db: Session, owner: User, calendar_id: uuid.UUID, email: str, role: ShareRole) -> ShareOut:
    cal = cal_repo.get_calendar(db, owner.id, calendar_id)
    recipient = db.scalar(select(User).where(User.email == email.strip().lower(), User.is_active.is_(True)))
    if recipient is None:
        raise NotFoundError("No My Calendar account uses that e-mail address", code="user_not_found")
    if recipient.id == owner.id:
        raise AppError("You already own this calendar", code="share_with_self")
    share = db.scalar(
        select(CalendarShare).where(CalendarShare.calendar_id == cal.id, CalendarShare.user_id == recipient.id)
    )
    if share is not None:
        if share.role != role:
            share.role = role
            _notify_shared(db, owner, cal, recipient, role, changed=True)
    else:
        count = db.scalar(select(func.count()).select_from(CalendarShare).where(CalendarShare.calendar_id == cal.id))
        if count and count >= MAX_SHARES_PER_CALENDAR:
            raise AppError("This calendar is shared with too many people", code="limit_reached")
        share = CalendarShare(calendar_id=cal.id, user_id=recipient.id, role=role)
        db.add(share)
        db.flush()
        _notify_shared(db, owner, cal, recipient, role, changed=False)
    db.commit()
    db.refresh(share)
    return _share_out(share)


def _get_share(db: Session, owner: User, calendar_id: uuid.UUID, share_id: uuid.UUID) -> CalendarShare:
    cal = cal_repo.get_calendar(db, owner.id, calendar_id)
    share = db.scalar(select(CalendarShare).where(CalendarShare.id == share_id, CalendarShare.calendar_id == cal.id))
    if share is None:
        raise NotFoundError("Share not found")
    return share


def update_share(db: Session, owner: User, calendar_id: uuid.UUID, share_id: uuid.UUID, role: ShareRole) -> ShareOut:
    share = _get_share(db, owner, calendar_id, share_id)
    if share.role != role:
        share.role = role
        _notify_shared(db, owner, share.calendar, share.user, role, changed=True)
    db.commit()
    db.refresh(share)
    return _share_out(share)


def remove_share(db: Session, owner: User, calendar_id: uuid.UUID, share_id: uuid.UUID) -> None:
    db.delete(_get_share(db, owner, calendar_id, share_id))
    db.commit()


def leave_calendar(db: Session, user: User, calendar_id: uuid.UUID) -> None:
    """A recipient removes a calendar shared with them from their list."""
    share = db.scalar(
        select(CalendarShare).where(CalendarShare.calendar_id == calendar_id, CalendarShare.user_id == user.id)
    )
    if share is None:
        raise NotFoundError("Calendar not found")
    db.delete(share)
    db.commit()
