"""
Centralized logger for the Tekla Smart Drawing Automation Engine.
Emits to both console and a rotating file under logs/.
"""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional


LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = LOG_DIR / "app.log"


class SuccessLevelFilter(logging.Filter):
    """Custom SUCCESS level sits between INFO (20) and WARNING (30)."""

    SUCCESS = 25


class _SuccessLogger(logging.Logger):
    def success(self, msg: str, *args, **kwargs) -> None:  # type: ignore[override]
        self.log(SuccessLevelFilter.SUCCESS, msg, *args, **kwargs)


class ColorFormatter(logging.Formatter):
    """ANSI color formatter for console output."""

    GREY = "\x1b[38;20m"
    GREEN = "\x1b[32;20m"
    YELLOW = "\x1b[33;20m"
    RED = "\x1b[31;20m"
    CYAN = "\x1b[36;20m"
    BOLD = "\x1b[1m"
    RESET = "\x1b[0m"

    LEVEL_COLORS = {
        logging.DEBUG: GREY,
        logging.INFO: CYAN,
        SuccessLevelFilter.SUCCESS: GREEN,
        logging.WARNING: YELLOW,
        logging.ERROR: RED,
        logging.CRITICAL: RED + BOLD,
    }

    def format(self, record: logging.LogRecord) -> str:
        color = self.LEVEL_COLORS.get(record.levelno, self.GREY)
        record.levelname = f"{color}{record.levelname:<7}{self.RESET}"
        return super().format(record)


def setup_logger(
    name: str = "tsdae",
    level: int = logging.INFO,
    log_to_file: bool = True,
) -> logging.Logger:
    """Configure and return the global application logger."""
    logging.setLoggerClass(_SuccessLogger)
    logging.addLevelName(SuccessLevelFilter.SUCCESS, "SUCCESS")

    logger = logging.getLogger(name)
    logger.setLevel(level)
    logger.propagate = False

    if logger.handlers:
        return logger

    fmt = "%(asctime)s %(levelname)s %(message)s"
    datefmt = "%H:%M:%S"

    if log_to_file:
        file_handler = RotatingFileHandler(
            LOG_FILE,
            maxBytes=10 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setLevel(level)
        file_handler.setFormatter(logging.Formatter(fmt, datefmt=datefmt))
        logger.addHandler(file_handler)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(level)
    console_handler.setFormatter(ColorFormatter(fmt, datefmt=datefmt))
    logger.addHandler(console_handler)

    return logger


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """Return the named child logger of the global app logger."""
    base = "tsdae"
    full = f"{base}.{name}" if name else base
    return logging.getLogger(full)


# Module-level singleton for convenience imports
app_logger = setup_logger()
