"""rename wishlistitem to mediaitem

Revision ID: 0003
Revises: 0002
Create Date: 2026-09-11

Renames WishlistItem to MediaItem - a wishlisted title is one kind of
MediaItem state (owned=False), not a separate concept, and the shorter name
reads better once the Library section (TODO 53) and other MediaItem views
beyond the Wishlist page exist. No column changes - this is purely the
table-name half of the app/models.py rename.
"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.rename_table("wishlistitem", "mediaitem")


def downgrade() -> None:
    op.rename_table("mediaitem", "wishlistitem")
