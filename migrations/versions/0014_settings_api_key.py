"""add settings.api_key

Revision ID: 0014
Revises: 0013
Create Date: 2026-09-24

The instance's API key (X-Api-Key) for the JSON API and API docs. Starts
NULL; app.auth.get_api_key generates it the first time it's needed.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0014"
down_revision: Union[str, Sequence[str], None] = "0013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("settings", sa.Column("api_key", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("settings", "api_key")
