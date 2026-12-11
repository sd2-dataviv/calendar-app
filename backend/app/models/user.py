from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamped, UUIDPk
from app.models.enums import CalendarViewName, Theme, TimeFormat
from app.models.types import str_enum


class User(UUIDPk, Timestamped, Base):
    __tablename__ = "users"

    # Always stored lower-cased (normalized in the schemas), so a plain unique index suffices.
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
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
