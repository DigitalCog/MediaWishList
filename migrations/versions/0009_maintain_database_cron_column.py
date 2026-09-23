"""add maintain_database_cron column

Revision ID: 0009
Revises: 0008
Create Date: 2026-09-23

New maintain_database scheduled job (VACUUM + PRAGMA integrity_check),
wired the same way as check_library_cron/backup_cron (0008): its own
5-field cron expression, default "0 3 * * *".
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: Union[str, Sequence[str], None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "settings", sa.Column("maintain_database_cron", sa.String(), nullable=False, server_default="0 3 * * *")
    )


def downgrade() -> None:
    op.drop_column("settings", "maintain_database_cron")
