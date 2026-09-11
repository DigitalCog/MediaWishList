"""baseline schema

Revision ID: 0001
Revises:
Create Date: 2026-09-06

This is a one-time adoption migration, not a normal Alembic revision - it
predates any migration history, so it has to safely converge *any*
pre-existing DB state to today's schema: a genuinely fresh/empty DB, a DB
already fully up to date, or a DB missing one or more columns that were
added to Movie/Settings after their tables were first created via
SQLModel.metadata.create_all, back before migrations existed (this isn't
hypothetical - it caught this repo's own local dev DB missing owned/
in_library, columns far older than the vote_average/asset_dir drift that
originally motivated moving to Alembic). Rather than hand-listing only
the columns known to have drifted, every column each table currently has
is checked, so nothing gets missed the same way again.

Every migration written *after* this one should be a normal, single-purpose
`alembic revision --autogenerate` script - the app always runs
`alembic upgrade head` from now on, so schema drift like this shouldn't
recur.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Single source of truth for each table's columns, shared between the
# fresh-install (create_table) and existing-DB (add_column) paths below -
# so a column can't be present in one path's list and missing from the
# other's, which is exactly the gap that let owned/in_library slip through
# an earlier draft of this migration.
MOVIE_COLUMNS = [
    ("id", sa.Integer(), {"nullable": False, "primary_key": True}),
    ("title", sa.String(), {"nullable": False}),
    ("year", sa.Integer(), {"nullable": True}),
    ("tmdb_id", sa.Integer(), {"nullable": True}),
    ("poster_path", sa.String(), {"nullable": True}),
    ("overview", sa.String(), {"nullable": True}),
    ("vote_average", sa.Float(), {"nullable": True}),
    ("owned", sa.Boolean(), {"nullable": False, "server_default": sa.false()}),
    ("in_library", sa.Boolean(), {"nullable": False, "server_default": sa.false()}),
    ("added_at", sa.DateTime(), {"nullable": False, "server_default": sa.func.current_timestamp()}),
]

SETTINGS_COLUMNS = [
    ("id", sa.Integer(), {"nullable": False, "primary_key": True}),
    ("log_level", sa.String(), {"nullable": False, "server_default": "INFO"}),
    ("scheduler_interval_minutes", sa.Integer(), {"nullable": False, "server_default": "60"}),
    ("asset_dir", sa.String(), {"nullable": False, "server_default": "./assets"}),
]


def _sync_table(inspector, existing_tables, table_name, columns) -> None:
    if table_name not in existing_tables:
        op.create_table(table_name, *[sa.Column(name, coltype, **kwargs) for name, coltype, kwargs in columns])
        return

    existing_columns = {c["name"] for c in inspector.get_columns(table_name)}
    for name, coltype, kwargs in columns:
        if name in existing_columns:
            continue
        # primary_key isn't a valid add_column kwarg, and a PK column is
        # never actually missing from an existing table in practice.
        add_kwargs = {k: v for k, v in kwargs.items() if k != "primary_key"}
        op.add_column(table_name, sa.Column(name, coltype, **add_kwargs))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = inspector.get_table_names()

    _sync_table(inspector, existing_tables, "movie", MOVIE_COLUMNS)
    _sync_table(inspector, existing_tables, "settings", SETTINGS_COLUMNS)


def downgrade() -> None:
    # No downgrade path: this migration is a defensive baseline adoption
    # step, not a reversible schema change - going "back" from here would
    # mean deciding whether to drop columns that predate migration tracking
    # entirely, which isn't a meaningful operation.
    raise NotImplementedError("0001_baseline_schema has no downgrade path")
