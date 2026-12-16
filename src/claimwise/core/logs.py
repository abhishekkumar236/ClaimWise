import logging


def configure_logging() -> None:
    """INFO and above to stderr, with time, level and logger name. The API and the worker each call it once at start.
    It does nothing when logging is set up already (for example under pytest)."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
