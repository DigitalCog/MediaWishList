"""add per-job cron schedule columns

Revision ID: 0008
Revises: 0007
Create Date: 2026-09-17

Per user: the scheduled-jobs checkboxes (TODO 25) weren't enough on their
own, and neither was a simpler "every N minutes/hours" or "daily at HH:MM"
- full crontab syntax is wanted instead. Every toggleable job
(check_library, backup_database, and any future one - TODO 45, TODO 71)
runs on its own 5-field cron expression (default "0 3 * * *" = daily at
3am), independent of scheduler_interval_minutes (heartbeat-only now).
app.scheduler.parse_cron builds the actual CronTrigger via
apscheduler.triggers.cron.CronTrigger.from_crontab.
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
        "settings", sa.Column("check_library_cron", sa.String(), nullable=False, server_default="0 3 * * *")
    )
    op.add_column(
        "settings", sa.Column("backup_cron", sa.String(), nullable=False, server_default="0 3 * * *")
    )


def downgrade() -> None:
    op.drop_column("settings", "backup_cron")
    op.drop_column("settings", "check_library_cron")
