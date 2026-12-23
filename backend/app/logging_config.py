import logging
import os


def configure_logging() -> None:
    """Timestamped logs on stderr for the app's own loggers.

    Uvicorn only configures its own loggers; without this, everything the app
    logs below WARNING (digests sent, reminders sent, backups) is dropped.
    """
    level = os.environ.get("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    # Chatty at INFO: one line per outgoing request
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("alembic.runtime.plugins").setLevel(logging.WARNING)
