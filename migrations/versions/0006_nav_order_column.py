"""add nav_order column

Revision ID: 0006
Revises: 0005
Create Date: 2026-09-16

Persisted sidebar link order (Wishlist/Library/Search/Settings), editable
only from the Settings page's drag-to-reorder widget - the live sidebar
itself doesn't accept drags directly, to avoid an accidental reorder from
a long/dragged click during normal navigation.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: Union[str, Sequence[str], None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "settings",
        sa.Column(
            "nav_order",
            sa.JSON(),
            nullable=False,
            server_default='["wishlist", "library", "search", "settings"]',
        ),
    )


def downgrade() -> None:
    op.drop_column("settings", "nav_order")
