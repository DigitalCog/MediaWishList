"""add user.session_version

Revision ID: 0013
Revises: 0012
Create Date: 2026-09-24

Kept in the session cookie at login and compared on every request, so a
password change (app.auth.set_password bumps it) ends that account's
other sessions. Existing sessions carry no version and count as 0, so
they stay valid through this upgrade.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0013"
down_revision: Union[str, Sequence[str], None] = "0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("user", sa.Column("session_version", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("user", "session_version")
