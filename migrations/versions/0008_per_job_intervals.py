"""add per-job interval amount/unit columns

Revision ID: 0008
Revises: 0007
Create Date: 2026-09-17

Per user: the scheduled-jobs checkboxes (TODO 25) weren't enough on their
own - check_library and backup_database each need their own configurable
interval instead of sharing scheduler_interval_minutes (which now only
drives heartbeat) or a hardcoded 24h. Each job's interval is an
amount + unit pair ("minutes" or "hours", user's choice per job) rather
than a fixed-unit number, so e.g. backup can be set to "every 90 minutes"
just as easily as "every 6 hours" - app.services.interval_to_minutes
converts to the total-minutes value app.scheduler actually schedules with.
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
        "settings", sa.Column("check_library_interval_amount", sa.Integer(), nullable=False, server_default="60")
    )
    op.add_column(
        "settings", sa.Column("check_library_interval_unit", sa.String(), nullable=False, server_default="minutes")
    )
    op.add_column(
        "settings", sa.Column("backup_interval_amount", sa.Integer(), nullable=False, server_default="24")
    )
    op.add_column(
        "settings", sa.Column("backup_interval_unit", sa.String(), nullable=False, server_default="hours")
    )


def downgrade() -> None:
    op.drop_column("settings", "backup_interval_unit")
    op.drop_column("settings", "backup_interval_amount")
    op.drop_column("settings", "check_library_interval_unit")
    op.drop_column("settings", "check_library_interval_amount")
