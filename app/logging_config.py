"""
Configures Python's logging module to write leveled output to stdout, so
Docker/Unraid capture it in the container logs.
"""
import logging

from app.config import LOG_LEVEL


def configure_logging() -> None:
    logging.basicConfig(
        level=LOG_LEVEL,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
