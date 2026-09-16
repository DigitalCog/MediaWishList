"""add check_library_interval_minutes, backup_interval_hours columns

Revision ID: 0008
Revises: 0007
Create Date: 2026-09-17

Per user: the scheduled-jobs checkboxes (TODO 25) weren't enough on their
own - check_library and backup_database each need their own configurable
interval instead of sharing scheduler_interval_minutes (which now only
drives heartbeat) or a hardcoded 24h.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: Union[str, Sequence[str], None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "settings", sa.Column("check_library_interval_minutes", sa.Integer(), nullable=False, server_default="60")
    )
    op.add_column(
        "settings", sa.Column("backup_interval_hours", sa.Integer(), nullable=False, server_default="24")
    )


def downgrade() -> None:
    op.drop_column("settings", "backup_interval_hours")
    op.drop_column("settings", "check_library_interval_minutes")
