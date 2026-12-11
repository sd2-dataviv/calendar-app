from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamped, UUIDPk
from app.models.calendar import Calendar, EventCategory
from app.models.enums import AttendeeStatus, EventStatus
from app.models.types import str_enum


class Event(UUIDPk, Timestamped, Base):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint("end_at >= start_at", name="ck_events_end_after_start"),
        Index("ix_events_calendar_start", "calendar_id", "start_at"),
        Index("ix_events_calendar_end", "calendar_id", "end_at"),
    )

    calendar_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("calendars.id", ondelete="CASCADE"), nullable=False
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("event_categories.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    all_day: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    status: Mapped[EventStatus] = mapped_column(
        str_enum(EventStatus, "event_status"), default=EventStatus.confirmed, nullable=False
    )
    # RFC 5545 RRULE string. Reserved for Phase 2 (recurring events); unused in the MVP.
    rrule: Mapped[str | None] = mapped_column(String(500), nullable=True)

    calendar: Mapped[Calendar] = relationship(lazy="joined")
    category: Mapped[EventCategory | None] = relationship(lazy="joined")
    attendees: Mapped[list[EventAttendee]] = relationship(
        back_populates="event", cascade="all, delete-orphan", lazy="selectin",
        order_by="EventAttendee.email",
    )
    reminders: Mapped[list["Reminder"]] = relationship(  # noqa: F821
        back_populates="event", cascade="all, delete-orphan", lazy="selectin",
        order_by="Reminder.minutes_before",
    )


class EventAttendee(UUIDPk, Timestamped, Base):
    __tablename__ = "event_attendees"

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), index=True, nullable=False
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    response_status: Mapped[AttendeeStatus] = mapped_column(
        str_enum(AttendeeStatus, "attendee_status"), default=AttendeeStatus.needs_action, nullable=False
    )

    event: Mapped[Event] = relationship(back_populates="attendees")
