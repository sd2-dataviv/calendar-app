"""calendar sharing, working hours, notification preferences

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-11 10:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_TYPES = ("event_reminder", "task_due", "system")
NEW_TYPES = (*OLD_TYPES, "calendar_shared", "daily_agenda", "weekly_report")


def _type_check(values: tuple[str, ...]) -> str:
    return "type IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.create_table(
        "calendar_shares",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("calendar_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "role",
            sa.Enum("free_busy", "view", "edit", name="share_role", native_enum=False, create_constraint=True, length=32),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["calendar_id"], ["calendars.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("calendar_id", "user_id", name="uq_calendar_shares_calendar_user"),
    )
    op.create_index("ix_calendar_shares_user_id", "calendar_shares", ["user_id"])

    prefs = [
        sa.Column("work_start_minutes", sa.Integer(), server_default="540", nullable=False),
        sa.Column("work_end_minutes", sa.Integer(), server_default="1020", nullable=False),
        sa.Column("work_days", postgresql.ARRAY(sa.Integer()), server_default="{1,2,3,4,5}", nullable=False),
        sa.Column("notification_channels", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("task_reminder_minutes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("quiet_hours_enabled", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("quiet_start_minutes", sa.Integer(), server_default="1320", nullable=False),
        sa.Column("quiet_end_minutes", sa.Integer(), server_default="420", nullable=False),
        sa.Column("daily_agenda_enabled", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("weekly_report_enabled", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("digest_minutes", sa.Integer(), server_default="420", nullable=False),
        sa.Column("last_agenda_on", sa.Date(), nullable=True),
        sa.Column("last_report_on", sa.Date(), nullable=True),
    ]
    for col in prefs:
        op.add_column("user_preferences", col)

    op.add_column("notifications", sa.Column("email_after", sa.DateTime(timezone=True), nullable=True))
    op.add_column("notifications", sa.Column("calendar_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "notifications_calendar_id_fkey", "notifications", "calendars", ["calendar_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index(
        "ix_notifications_email_deferred",
        "notifications",
        ["email_after"],
        postgresql_where=sa.text("emailed_at IS NULL AND email_after IS NOT NULL"),
    )
    op.drop_constraint("notification_type", "notifications", type_="check")
    op.create_check_constraint("notification_type", "notifications", _type_check(NEW_TYPES))


def downgrade() -> None:
    op.execute("DELETE FROM notifications WHERE NOT (" + _type_check(OLD_TYPES) + ")")
    op.drop_constraint("notification_type", "notifications", type_="check")
    op.create_check_constraint("notification_type", "notifications", _type_check(OLD_TYPES))
    op.drop_index("ix_notifications_email_deferred", table_name="notifications")
    op.drop_constraint("notifications_calendar_id_fkey", "notifications", type_="foreignkey")
    op.drop_column("notifications", "calendar_id")
    op.drop_column("notifications", "email_after")
    for name in (
        "last_report_on", "last_agenda_on", "digest_minutes", "weekly_report_enabled", "daily_agenda_enabled",
        "quiet_end_minutes", "quiet_start_minutes", "quiet_hours_enabled", "task_reminder_minutes",
        "notification_channels", "work_days", "work_end_minutes", "work_start_minutes",
    ):
        op.drop_column("user_preferences", name)
    op.drop_index("ix_calendar_shares_user_id", table_name="calendar_shares")
    op.drop_table("calendar_shares")
