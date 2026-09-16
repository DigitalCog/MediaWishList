"""add theme, grid_density, disabled_jobs columns

Revision ID: 0007
Revises: 0006
Create Date: 2026-09-17

Three Settings-page fields (TODO 15/16/25): theme (system/light/dark,
overrides the current prefers-color-scheme-only behavior), grid_density
(comfy/compact, the poster grid's spacing), and disabled_jobs (a JSON
list of scheduler job ids the user has paused - heartbeat is never in
this list, it isn't user-toggleable). All three are always user-editable,
same as library_group_by/nav_order - no env var for any of them.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: Union[str, Sequence[str], None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("settings", sa.Column("theme", sa.String(), nullable=False, server_default="system"))
    op.add_column("settings", sa.Column("grid_density", sa.String(), nullable=False, server_default="comfy"))
    op.add_column("settings", sa.Column("disabled_jobs", sa.JSON(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("settings", "disabled_jobs")
    op.drop_column("settings", "grid_density")
    op.drop_column("settings", "theme")
