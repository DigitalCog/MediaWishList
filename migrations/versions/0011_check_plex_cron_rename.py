"""rename check_library_cron to check_plex_cron

Revision ID: 0011
Revises: 0010
Create Date: 2026-09-23

The check_library scheduled job is now check_plex (app/scheduler.py) -
only registered/toggleable when Plex is actually configured, no longer a
single job covering "whatever's configured". Jellyfin gets its own
check_jellyfin job (and column) later, as part of TODO 41, not by
resurrecting a shared column. Per this repo's no-back-compat-needed
convention, this is a plain rename - no data migration for any existing
Settings.disabled_jobs row that happens to already contain the string
"check_library"; it just becomes a harmlessly-ignored value.
"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0011"
down_revision: Union[str, Sequence[str], None] = "0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("settings", "check_library_cron", new_column_name="check_plex_cron")


def downgrade() -> None:
    op.alter_column("settings", "check_plex_cron", new_column_name="check_library_cron")
