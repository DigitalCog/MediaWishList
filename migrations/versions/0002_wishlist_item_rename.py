"""rename movie to wishlistitem, add media_type

Revision ID: 0002
Revises: 0001
Create Date: 2026-09-11

Generalizes the movie-only table into WishlistItem (TODO 49), the
foundation for TV series support (TODO 50/51/52): renames the movie table
to wishlistitem and adds media_type, backfilled to "movie" for every
existing row - nothing can create a "tv" entry yet, so that backfill is
always correct as of this migration.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.rename_table("movie", "wishlistitem")
    op.add_column("wishlistitem", sa.Column("media_type", sa.String(), nullable=False, server_default="movie"))


def downgrade() -> None:
    op.drop_column("wishlistitem", "media_type")
    op.rename_table("wishlistitem", "movie")
