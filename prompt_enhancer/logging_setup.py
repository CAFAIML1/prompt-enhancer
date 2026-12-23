"""Rotating file logging with automatic secret redaction."""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .security import redact_secrets


class RedactingFilter(logging.Filter):
    """Logging filter that scrubs detected secrets from formatted messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            scrubbed = redact_secrets(rendered, level="balanced")
            if scrubbed != rendered:
                record.msg = scrubbed
                record.args = ()
        except Exception:  # noqa: BLE001, S110
            pass
        return True


def resolve_log_path() -> Path:
    """Return the path for the rotating application log file."""
    if getattr(sys, "frozen", False):
        if sys.platform == "win32":
            base = (
                Path(os.environ.get("APPDATA", "") or str(Path.home())) / "Prompt Enhancer" / "logs"
            )
        else:
            xdg_state = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
            base = Path(xdg_state) / "prompt-enhancer" / "logs"
    else:
        base = Path(__file__).resolve().parent.parent / "logs"
    return base / "prompt_enhancer.log"


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure and return the application logger with secret redaction."""
    logger = logging.getLogger("prompt_enhancer")
    if logger.handlers:
        return logger

    logger.setLevel(level)
    logger.addFilter(RedactingFilter())

    log_path = resolve_log_path()
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_path,
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        logger.addHandler(handler)
    except OSError:
        logger.addHandler(logging.NullHandler())
    return logger
