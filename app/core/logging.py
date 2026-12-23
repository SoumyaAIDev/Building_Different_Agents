"""Logging setup: one consistent format for every module."""

import logging
import sys


def setup_logging(level: str = "INFO") -> None:
    """Configure the root logger to print readable lines to the console."""
    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        stream=sys.stdout,
        force=True, # replace any earlier configuration
    )
    # Uvicorn's access log is noisy; keep it at WARNING
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)