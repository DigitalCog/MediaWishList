"""add poster_cleanup_cron column

Revision ID: 0010
Revises: 0009
Create Date: 2026-09-23

New cleanup_posters scheduled job (prunes app.posters.POSTER_DIR of
anything no longer referenced by a MediaItem), wired the same way as the
other per-job cron columns (0008, 0009): its own 5-field cron expression,
default "0 3 * * *".
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0010"
down_revision: Union[str, Sequence[str], None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "settings", sa.Column("poster_cleanup_cron", sa.String(), nullable=False, server_default="0 3 * * *")
    )


def downgrade() -> None:
    op.drop_column("settings", "poster_cleanup_cron")
