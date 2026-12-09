"""Activity logging (extension feature: log user activity)."""
from __future__ import annotations

import logging
from pathlib import Path


class ActivityLogger:
    """Thin wrapper around the standard logging module, writing to a file."""

    def __init__(self, log_file: Path, name: str = "basket_system") -> None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        self._logger = logging.getLogger(name)
        self._logger.setLevel(logging.INFO)
        if not self._logger.handlers:  # avoid duplicate handlers on re-init
            handler = logging.FileHandler(log_file, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
            self._logger.addHandler(handler)

    def info(self, message: str) -> None:
        self._logger.info(message)

    def warning(self, message: str) -> None:
        self._logger.warning(message)

    def error(self, message: str) -> None:
        self._logger.error(message)
