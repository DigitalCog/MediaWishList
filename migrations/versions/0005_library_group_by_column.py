"""add library_group_by column

Revision ID: 0005
Revises: 0004
Create Date: 2026-09-16

Which category the Library page (TODO 53) groups owned items into -
"media_type" (Movies/TV, the default) or "format" (Blu-ray/DVD/Digital/
Unspecified). Always user-editable from the Settings page, unlike
LOG_LEVEL/SCHEDULER_INTERVAL_MINUTES/ASSET_DIR - there's no env var for it.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: Union[str, Sequence[str], None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "settings", sa.Column("library_group_by", sa.String(), nullable=False, server_default="media_type")
    )


def downgrade() -> None:
    op.drop_column("settings", "library_group_by")
