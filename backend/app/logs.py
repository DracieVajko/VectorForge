"""Engine log: one file per day, deleted after the number of days in Settings."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from pathlib import Path

LOGGER_NAME = "app"
SECONDS_PER_DAY = 86_400


class DailyFileHandler(logging.Handler):
    """Append records to ``engine-YYYY-MM-DD.log``; the file opens on first use."""

    def __init__(self, directory: Path) -> None:
        super().__init__(level=logging.INFO)
        self.directory = directory
        self.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            name = f"engine-{datetime.now(UTC):%Y-%m-%d}.log"
            with open(self.directory / name, "a", encoding="utf-8") as handle:
                handle.write(self.format(record) + "\n")
        except OSError:
            self.handleError(record)


def configure_logging(directory: Path) -> None:
    """Send the application's log records to daily files in ``directory``."""
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        if isinstance(handler, DailyFileHandler):
            logger.removeHandler(handler)
    logger.addHandler(DailyFileHandler(directory))
    logger.setLevel(logging.INFO)


def prune_logs(directory: Path, keep_days: int, now: float | None = None) -> list[str]:
    """Delete log files that were last written more than ``keep_days`` ago."""
    limit = (time.time() if now is None else now) - keep_days * SECONDS_PER_DAY
    removed: list[str] = []
    for path in sorted(directory.glob("*.log*")) if directory.is_dir() else []:
        try:
            if path.is_file() and path.stat().st_mtime < limit:
                path.unlink()
                removed.append(path.name)
        except OSError:
            continue  # in use, or already gone
    return removed
