"""Shared pytest configuration for the backend suite.

The ``requires_cli`` marker centralizes the native-CLI skip convention: every
test that traces through the Rust binary is skipped cleanly when it is absent,
instead of four copied skipif expressions and inline pytest.skip calls.
"""

from __future__ import annotations

import os
import tempfile

import pytest

# Tests must never read or write the settings, logs and projects of the person
# who runs them. Set before the application is imported.
_DATA_DIR = tempfile.TemporaryDirectory(prefix="vectorforge-tests-", ignore_cleanup_errors=True)
os.environ["VECTORFORGE_USER_DATA_DIR"] = _DATA_DIR.name

from app.engines.vectorize import find_cli_executable

CLI_SKIP_REASON = "native vectorforge CLI not built (cargo build -p vectorforge-cli)"


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "requires_cli: test needs the native vectorforge CLI")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if find_cli_executable() is not None:
        return
    skip = pytest.mark.skip(reason=CLI_SKIP_REASON)
    for item in items:
        if "requires_cli" in item.keywords:
            item.add_marker(skip)
