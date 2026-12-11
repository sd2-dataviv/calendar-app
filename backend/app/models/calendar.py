from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamped, UUIDPk
from app.models.enums import CalendarType, ShareRole
from app.models.types import str_enum


class Calendar(UUIDPk, Timestamped, Base):
    __tablename__ = "calendars"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    color: Mapped[str] = mapped_column(String(7), nullable=False, default="#4f46e5")
    type: Mapped[CalendarType] = mapped_column(
        str_enum(CalendarType, "calendar_type"), default=CalendarType.personal, nullable=False
    )
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    shares: Mapped[list[CalendarShare]] = relationship(
        back_populates="calendar", cascade="all, delete-orphan", passive_deletes=True, lazy="select"
    )


class CalendarShare(UUIDPk, Timestamped, Base):
    """Access to a calendar granted by its owner to another registered user."""

    __tablename__ = "calendar_shares"
    __table_args__ = (UniqueConstraint("calendar_id", "user_id", name="uq_calendar_shares_calendar_user"),)

    calendar_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("calendars.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role: Mapped[ShareRole] = mapped_column(str_enum(ShareRole, "share_role"), nullable=False)

    calendar: Mapped[Calendar] = relationship(back_populates="shares")
    user: Mapped["User"] = relationship(lazy="joined")  # noqa: F821


class EventCategory(UUIDPk, Timestamped, Base):
    __tablename__ = "event_categories"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    color: Mapped[str] = mapped_column(String(7), nullable=False, default="#64748b")
