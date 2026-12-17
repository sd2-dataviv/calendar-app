from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamped, UUIDPk
from app.models.enums import CalendarViewName, Theme, TimeFormat
from app.models.types import str_enum


class User(UUIDPk, Timestamped, Base):
    __tablename__ = "users"

    # Always stored lower-cased (normalized in the schemas), so a plain unique index suffices.
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    # The `sub` of the WorkflowHub account this user belongs to. E-mails can change; this doesn't.
    platform_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    preferences: Mapped[UserPreferences] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan", lazy="joined"
    )


class UserPreferences(UUIDPk, Timestamped, Base):
    __tablename__ = "user_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    week_start: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # 0=Sun, 1=Mon
    default_view: Mapped[CalendarViewName] = mapped_column(
        str_enum(CalendarViewName, "calendar_view"), default=CalendarViewName.week, nullable=False
    )
    time_format: Mapped[TimeFormat] = mapped_column(
        str_enum(TimeFormat, "time_format"), default=TimeFormat.h12, nullable=False
    )
    default_reminder_minutes: Mapped[int | None] = mapped_column(Integer, default=10, nullable=True)
    theme: Mapped[Theme] = mapped_column(str_enum(Theme, "theme"), default=Theme.system, nullable=False)
    email_notifications: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    # --- Working hours (used by the scheduling assistant, free-slot finder and analytics) ---
    work_start_minutes: Mapped[int] = mapped_column(Integer, default=540, server_default="540", nullable=False)
    work_end_minutes: Mapped[int] = mapped_column(Integer, default=1020, server_default="1020", nullable=False)
    # ISO weekdays, 1 = Monday ... 7 = Sunday.
    work_days: Mapped[list[int]] = mapped_column(
        ARRAY(Integer), default=lambda: [1, 2, 3, 4, 5], server_default="{1,2,3,4,5}", nullable=False
    )
    # --- Notification preferences ---
    # Per-type channel switches, e.g. {"task_due": {"email": false, "browser": true}}.
    # Missing keys take the defaults in app.schemas.user.
    notification_channels: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}", nullable=False)
    task_reminder_minutes: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    quiet_hours_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    quiet_start_minutes: Mapped[int] = mapped_column(Integer, default=1320, server_default="1320", nullable=False)
    quiet_end_minutes: Mapped[int] = mapped_column(Integer, default=420, server_default="420", nullable=False)
    daily_agenda_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    weekly_report_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    # Local time of day the agenda / report goes out.
    digest_minutes: Mapped[int] = mapped_column(Integer, default=420, server_default="420", nullable=False)
    last_agenda_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_report_on: Mapped[date | None] = mapped_column(Date, nullable=True)

    user: Mapped[User] = relationship(back_populates="preferences")


class RefreshToken(UUIDPk, Base):
    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
