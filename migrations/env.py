from logging.config import fileConfig

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging. disable_existing_loggers=False:
# the app manages its own logging (app.logging_config) and runs migrations
# as part of normal startup/tests, not as a standalone CLI - fileConfig's
# default of disabling every logger not listed in alembic.ini would
# otherwise silently kill logging for the rest of the app (e.g. app.tmdb).
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Import app.models so SQLModel.metadata is populated with
# WishlistItem/Settings before autogenerate (or the online/offline branches
# below) inspect it.
from app import models  # noqa: E402,F401
from sqlmodel import SQLModel  # noqa: E402

target_metadata = SQLModel.metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    The app always injects its real engine via config.attributes
    (see app.database.run_migrations) rather than relying on
    sqlalchemy.url, so a schema change never runs against a different
    DB file than the one the app itself is using. Falling back to
    engine_from_config only matters for local dev CLI usage (e.g.
    `alembic revision --autogenerate`), where alembic.ini's dev-default
    URL is used instead.
    """
    connectable = config.attributes.get("connectable")
    if connectable is None:
        connectable = engine_from_config(
            config.get_section(config.config_ini_section, {}),
            prefix="sqlalchemy.",
            poolclass=pool.NullPool,
        )

    with connectable.connect() as connection:
        # render_as_batch: SQLite can't ALTER most column changes in place -
        # batch mode recreates the table under the hood when needed. Not
        # required for the simple ADD COLUMNs today, but future-proofs
        # renames/drops without needing to revisit this file later.
        context.configure(
            connection=connection, target_metadata=target_metadata, render_as_batch=True
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
