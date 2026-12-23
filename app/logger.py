"""Centralized logging for Oudex.

Design goals:
- Never crash the app because logging failed.
- Persist logs in a stable per-user directory (AppData on Windows).
- Provide a helper to capture exceptions with full traceback.
"""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from typing import Optional

from app.branding import APP_NAME, user_data_dir


_LOGGER: Optional[logging.Logger] = None


def _user_data_dir() -> str:
    d = str(user_data_dir())
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        # last resort: current directory
        d = os.getcwd()
    return d


def get_logger() -> logging.Logger:
    """Return a configured singleton logger."""
    global _LOGGER
    if _LOGGER is not None:
        return _LOGGER

    log = logging.getLogger(APP_NAME)
    log.setLevel(logging.INFO)
    log.propagate = False

    # Avoid duplicate handlers if re-imported
    if not log.handlers:
        try:
            log_dir = _user_data_dir()
            log_path = os.path.join(log_dir, "errors.log")
            handler = RotatingFileHandler(
                log_path,
                maxBytes=1_000_000,
                backupCount=5,
                encoding="utf-8",
            )
            fmt = logging.Formatter(
                "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
            handler.setFormatter(fmt)
            log.addHandler(handler)
        except Exception:
            # If file logging fails, keep a console handler (may be ignored in packaged app)
            try:
                ch = logging.StreamHandler()
                ch.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
                log.addHandler(ch)
            except Exception:
                pass

    _LOGGER = log
    return log


def log_exception(msg: str, exc: BaseException) -> None:
    """Log an exception with traceback (best effort)."""
    try:
        get_logger().exception(msg, exc_info=exc)
    except Exception:
        # Never break the app for logging
        pass
