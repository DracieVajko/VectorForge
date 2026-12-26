"""File access that survives a short lock by another program."""

from __future__ import annotations

import time
from collections.abc import Callable

# About one second in total.
_WAITS = (0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.3)


def retry_locked[T](action: Callable[[], T]) -> T:
    """Run ``action`` again while Windows reports the file as locked.

    Windows refuses to open or replace a file for the moment in which another
    thread, a virus scanner or a backup program uses it. A lasting refusal is
    raised unchanged.
    """
    for wait in _WAITS:
        try:
            return action()
        except PermissionError:
            time.sleep(wait)
    return action()
