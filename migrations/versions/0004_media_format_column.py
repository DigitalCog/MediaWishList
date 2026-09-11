"""add media_formats column

Revision ID: 0004
Revises: 0003
Create Date: 2026-09-11

TODO 54: free-text formats (e.g. ["Blu-ray", "DVD"]) for an owned
MediaItem - a JSON array since an item can be owned in more than one
format at once. Defaults to an empty array; app.services enforces that
it's only ever non-empty while owned is True, not the schema. Feeds the
Library section (TODO 53).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "mediaitem", sa.Column("media_formats", sa.JSON(), nullable=False, server_default="[]")
    )


def downgrade() -> None:
    op.drop_column("mediaitem", "media_formats")
