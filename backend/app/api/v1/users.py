from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.core.errors import AppError, ForbiddenError
from app.schemas.user import PasswordChange, PreferencesOut, PreferencesUpdate, UserOut, UserUpdate
from app.services import auth as auth_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserOut)
def get_me(user: CurrentUser):
    return user


@router.patch("/me", response_model=UserOut)
def update_me(data: UserUpdate, user: CurrentUser, db: DbSession):
    for k, v in data.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(user, k, v)
    db.commit()
    db.refresh(user)
    return user


@router.get("/me/preferences", response_model=PreferencesOut)
def get_preferences(user: CurrentUser):
    return user.preferences


@router.put("/me/preferences", response_model=PreferencesOut)
def update_preferences(data: PreferencesUpdate, user: CurrentUser, db: DbSession):
    prefs = user.preferences
    values = data.model_dump(exclude_unset=True)
    channels = values.pop("notification_channels", None)
    for k, v in values.items():
        if v is None and k != "default_reminder_minutes":
            continue
        setattr(prefs, k, v)
    if channels:
        merged = {t: dict(c) for t, c in (prefs.notification_channels or {}).items()}
        for t, c in channels.items():
            merged.setdefault(t, {}).update({k: v for k, v in c.items() if v is not None})
        prefs.notification_channels = merged  # new object, so the JSONB change is detected
    if prefs.work_end_minutes <= prefs.work_start_minutes:
        db.rollback()
        raise AppError("Working hours must end after they start", code="invalid_working_hours")
    db.commit()
    db.refresh(prefs)
    return prefs


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(data: PasswordChange, user: CurrentUser, db: DbSession):
    if settings.platform_login:
        raise ForbiddenError("Change your password on the platform", code="platform_managed")
    auth_service.change_password(db, user, data.current_password, data.new_password)
