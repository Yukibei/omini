import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path


def configure_logging() -> None:
    log_dir = Path(os.environ["OMINI_LOG_DIR"])
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        log_dir / "python-review.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logger = logging.getLogger("omini.review")
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    logger.propagate = False


def close_logging() -> None:
    logger = logging.getLogger("omini.review")
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()
