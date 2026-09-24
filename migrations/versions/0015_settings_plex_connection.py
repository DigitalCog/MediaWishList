"""add settings.plex_host, plex_port, plex_token

Revision ID: 0015
Revises: 0014
Create Date: 2026-09-24

The Plex connection becomes editable on the Settings page. Each column is
only used while its PLEX_HOST/PLEX_PORT/PLEX_TOKEN env var is unset, so
existing env-configured installs keep working unchanged.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0015"
down_revision: Union[str, Sequence[str], None] = "0014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("settings", sa.Column("plex_host", sa.String(), nullable=True))
    op.add_column("settings", sa.Column("plex_port", sa.Integer(), nullable=False, server_default="32400"))
    op.add_column("settings", sa.Column("plex_token", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("settings", "plex_token")
    op.drop_column("settings", "plex_port")
    op.drop_column("settings", "plex_host")
