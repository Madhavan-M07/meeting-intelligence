"""Make the app's own log records visible at the configured level (LOG_LEVEL).

Uvicorn sets up only its own loggers; without this, Python shows warnings and errors only, and
every INFO line from the app (query traces, "meeting is ready") is silently dropped.
"""

import logging

APP_LOGGER = "app"
LOG_FORMAT = "%(levelname)s %(name)s: %(message)s"


def configure_logging(level: str) -> None:
    """Idempotent: create_app may run more than once in one process (tests, reloads)."""
    logger = logging.getLogger(APP_LOGGER)
    logger.setLevel(level)
    if not any(getattr(h, "_app_handler", False) for h in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        handler._app_handler = True  # type: ignore[attr-defined]
        logger.addHandler(handler)
