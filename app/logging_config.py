"""
Configures Python's logging module to write leveled output to stdout, so
Docker/Unraid capture it in the container logs.
"""
import logging

from app.config import DEFAULT_LOG_LEVEL, LOG_LEVEL


def configure_logging() -> None:
    """Called once at startup, before the DB is even ready, so this can only
    use the env var (or the hardcoded default) - not a persisted Settings
    row. app.main's lifespan calls set_log_level once settings are loaded."""
    logging.basicConfig(
        level=LOG_LEVEL or DEFAULT_LOG_LEVEL,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def set_log_level(level: str) -> None:
    logging.getLogger().setLevel(level)
