"""Measure and remove VectorForge's own temporary files.

Only an explicit allowlist under the data directory is touched:

* ``temp/``         - scratch folders of OCR, reconstruction and curved text
* ``updates/``      - a downloaded installer, useless once it has run
* ``models/**/*.part`` - unfinished model downloads

Models, settings, projects, jobs (history and outputs), datasets and logs are
never touched. Symbolic links and junctions are skipped, never followed, so
nothing outside these folders can be reached. A file that is locked or in use
is skipped and counted; it never stops the rest.
"""

from __future__ import annotations

import os
import stat
import time
from dataclasses import dataclass
from pathlib import Path

PREFIX = "vectorforge-"
STALE_SECONDS = 24 * 60 * 60


@dataclass
class TempReport:
    files: int = 0
    bytes: int = 0
    skipped: int = 0

    def to_dict(self) -> dict[str, int]:
        return {"files": self.files, "bytes": self.bytes, "skipped": self.skipped}


def _is_link(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        is_junction = getattr(path, "is_junction", None)
        if is_junction is not None and is_junction():
            return True
        attrs = getattr(os.lstat(path), "st_file_attributes", 0)
        return bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
    except OSError:
        return True


def _entries(
    data_dir: Path, temp_dir: Path | None = None, models_dir: Path | None = None
) -> list[Path]:
    """Top-level items the cleanup may remove, in their allowlisted folders."""
    found: list[Path] = []
    for folder in (temp_dir or data_dir / "temp", data_dir / "updates"):
        if folder.is_dir() and not _is_link(folder):
            try:
                found.extend(sorted(folder.iterdir()))
            except OSError:
                pass
    models = models_dir or data_dir / "models"
    if models.is_dir() and not _is_link(models):
        for root, dirs, files in os.walk(models, followlinks=False):
            dirs[:] = [d for d in dirs if not _is_link(Path(root) / d)]
            found.extend(Path(root) / name for name in files if name.endswith(".part"))
    return found


def _walk(entry: Path) -> list[tuple[Path, int]]:
    """Regular files under ``entry`` (itself included), never through links."""
    if _is_link(entry):
        return []
    if entry.is_file():
        try:
            return [(entry, entry.stat().st_size)]
        except OSError:
            return []
    result: list[tuple[Path, int]] = []
    for root, dirs, files in os.walk(entry, followlinks=False):
        dirs[:] = [d for d in dirs if not _is_link(Path(root) / d)]
        for name in files:
            path = Path(root) / name
            if _is_link(path):
                continue
            try:
                result.append((path, path.stat().st_size))
            except OSError:
                pass
    return result


def _newest(entry: Path) -> float:
    newest = 0.0
    for path, _ in _walk(entry) or [(entry, 0)]:
        try:
            newest = max(newest, path.stat().st_mtime)
        except OSError:
            pass
    return newest


def measure(
    data_dir: Path, temp_dir: Path | None = None, models_dir: Path | None = None
) -> TempReport:
    report = TempReport()
    for entry in _entries(Path(data_dir), temp_dir, models_dir):
        for _, size in _walk(entry):
            report.files += 1
            report.bytes += size
    return report


def _remove_tree(entry: Path, report: TempReport) -> None:
    for path, size in _walk(entry):
        try:
            path.unlink()
            report.files += 1
            report.bytes += size
        except OSError:
            report.skipped += 1
    if entry.is_dir() and not _is_link(entry):
        for root, dirs, _ in os.walk(entry, topdown=False, followlinks=False):
            for d in dirs:
                folder = Path(root) / d
                if _is_link(folder):
                    continue
                try:
                    folder.rmdir()
                except OSError:
                    pass
        try:
            entry.rmdir()
        except OSError:
            pass


def clean(
    data_dir: Path,
    temp_dir: Path | None = None,
    models_dir: Path | None = None,
    *,
    older_than: float | None = None,
) -> TempReport:
    """Remove the allowlisted temp files; ``older_than`` (s) keeps newer ones."""
    report = TempReport()
    now = time.time()
    for entry in _entries(Path(data_dir), temp_dir, models_dir):
        if _is_link(entry):
            continue
        if older_than is not None and now - _newest(entry) < older_than:
            continue
        _remove_tree(entry, report)
    return report


def purge_stale(
    data_dir: Path, temp_dir: Path | None = None, models_dir: Path | None = None
) -> TempReport:
    """At start: remove own leftovers older than 24 h (a running task is newer)."""
    return clean(data_dir, temp_dir, models_dir, older_than=STALE_SECONDS)
