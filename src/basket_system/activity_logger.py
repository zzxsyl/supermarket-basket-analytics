"""Activity logging (extension feature: log user activity)."""
from __future__ import annotations

import logging
from pathlib import Path


class ActivityLogger:
    """Thin wrapper around the standard logging module, writing to a file."""

    def __init__(self, log_file: Path) -> None:
        log_file = Path(log_file).resolve()
        log_file.parent.mkdir(parents=True, exist_ok=True)
        # One logger per file. logging.getLogger(name) returns a process-wide
        # singleton, so a fixed name made a second ActivityLogger silently write
        # to the first one's file (bug B9 in docs/dev_log.md).
        self._logger = logging.getLogger(f"basket_system.activity.{log_file}")
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = False
        if not self._logger.handlers:  # same file again -> reuse, no duplicate lines
            handler = logging.FileHandler(log_file, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
            self._logger.addHandler(handler)

    def info(self, message: str) -> None:
        self._logger.info(message)

    def warning(self, message: str) -> None:
        self._logger.warning(message)

    def error(self, message: str) -> None:
        self._logger.error(message)
