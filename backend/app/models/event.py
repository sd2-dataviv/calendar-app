from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import ARRAY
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
        Index("ix_events_recurring", "recurring_event_id", "original_start_at"),
        Index(
            "uq_events_override_occurrence",
            "recurring_event_id",
            "original_start_at",
            unique=True,
            postgresql_where=text("recurring_event_id IS NOT NULL"),
        ),
        Index(
            "uq_events_calendar_ical_uid",
            "calendar_id",
            "ical_uid",
            unique=True,
            postgresql_where=text("ical_uid IS NOT NULL AND recurring_event_id IS NULL"),
        ),
        CheckConstraint(
            "rrule IS NULL OR recurring_event_id IS NULL", name="ck_events_override_not_recurring"
        ),
        CheckConstraint(
            "(recurring_event_id IS NULL) = (original_start_at IS NULL)", name="ck_events_override_original_start"
        ),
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
    # --- Recurrence (RFC 5545) ---------------------------------------------------------
    # A series "master" carries an RRULE (without the "RRULE:" prefix), expanded in `timezone`.
    rrule: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Original start instants of deleted occurrences (EXDATE).
    exdates: Mapped[list[datetime]] = mapped_column(
        ARRAY(DateTime(timezone=True)), nullable=False, server_default="{}", default=list
    )
    # End of the last occurrence (NULL = repeats forever). Lets range queries skip finished series.
    recurrence_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # An edited single occurrence ("override") points at its master and the start it replaces.
    recurring_event_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), nullable=True
    )
    original_start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # iCalendar UID for events imported from .ics files (enables re-import as an update).
    ical_uid: Mapped[str | None] = mapped_column(String(255), nullable=True)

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
