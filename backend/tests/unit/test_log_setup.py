import logging

from app.observability.log_setup import APP_LOGGER, configure_logging


def test_app_info_logs_are_shown_once_at_the_configured_level() -> None:
    configure_logging("INFO")
    configure_logging("INFO")  # create_app can run several times in one process

    logger = logging.getLogger(APP_LOGGER)
    assert logger.getEffectiveLevel() == logging.INFO
    assert sum(getattr(h, "_app_handler", False) for h in logger.handlers) == 1
