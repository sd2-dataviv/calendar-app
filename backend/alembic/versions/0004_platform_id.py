"""users.platform_id: the WorkflowHub account a user belongs to

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-16 10:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("platform_id", sa.String(length=64), nullable=True))
    op.create_unique_constraint("uq_users_platform_id", "users", ["platform_id"])


def downgrade() -> None:
    op.drop_constraint("uq_users_platform_id", "users", type_="unique")
    op.drop_column("users", "platform_id")
