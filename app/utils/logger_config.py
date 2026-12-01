"""Application logs to stdout and an optional persistent file."""

import logging
import os
from logging.handlers import RotatingFileHandler


def configure_logging() -> None:
    logger = logging.getLogger("app")
    if logger.handlers:
        return
    level = os.getenv("LOG_LEVEL", "INFO").upper()
    logger.setLevel(level)
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )
    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    logger.addHandler(stream)
    log_file = os.getenv("LOG_FILE", "").strip()
    if log_file:
        file_handler = RotatingFileHandler(log_file, maxBytes=5_000_000, backupCount=3)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    logger.propagate = False
