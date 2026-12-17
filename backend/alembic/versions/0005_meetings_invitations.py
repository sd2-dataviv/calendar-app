"""Meet Mind meetings and event invitations

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-17 10:00:00

Attendees saved before this migration keep invited_at = NULL: nobody was told about those
events, so they stay out of the attendees' calendars until someone invites them.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_TYPES = ("event_reminder", "task_due", "system", "calendar_shared", "daily_agenda", "weekly_report")
NEW_TYPES = (*OLD_TYPES, "event_invitation")


def _type_check(values: tuple[str, ...]) -> str:
    return "type IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.add_column("events", sa.Column("video_meeting", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("event_attendees", sa.Column("invited_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("event_attendees", sa.Column("invited_via", sa.String(length=8), nullable=True))
    op.create_index("ix_event_attendees_email", "event_attendees", ["email"])

    op.create_table(
        "event_meetings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("occurrence_start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("meeting_id", sa.String(length=64), nullable=False),
        sa.Column("join_code", sa.String(length=64), nullable=False),
        sa.Column("time_limit_minutes", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["event_id"], ["events.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_event_meetings_occurrence", "event_meetings", ["event_id", "occurrence_start_at"],
        unique=True, postgresql_nulls_not_distinct=True,
    )
    op.drop_constraint("notification_type", "notifications", type_="check")
    op.create_check_constraint("notification_type", "notifications", _type_check(NEW_TYPES))


def downgrade() -> None:
    op.execute("DELETE FROM notifications WHERE type = 'event_invitation'")
    op.drop_constraint("notification_type", "notifications", type_="check")
    op.create_check_constraint("notification_type", "notifications", _type_check(OLD_TYPES))
    op.drop_table("event_meetings")
    op.drop_index("ix_event_attendees_email", table_name="event_attendees")
    op.drop_column("event_attendees", "invited_via")
    op.drop_column("event_attendees", "invited_at")
    op.drop_column("events", "video_meeting")
