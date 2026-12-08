"""One cancellation contract for engines, workflows and providers.

Cooperative cancellation uses a token carried in the execution context and
observed at checkpoints. A running coroutine can additionally be cancelled
with standard asyncio task cancellation. A provider exposes a remote
``cancel(job_id)`` only where real out-of-band cancellation exists - the
OpenAI-compatible HTTP adapter has none (cancelling the task aborts the
request), so it does not pretend to have one.
"""

from __future__ import annotations

from dataclasses import dataclass, field


class CancelledError(Exception):
    """Raised by cooperative checkpoints after cancellation."""


@dataclass
class CancellationToken:
    """Mutable, shared flag observed by engines and workflow stages."""

    _cancelled: bool = field(default=False, repr=False)

    @property
    def is_cancelled(self) -> bool:
        return self._cancelled

    def cancel(self) -> None:
        self._cancelled = True

    def check(self) -> None:
        """Raise CancelledError when cancellation was requested."""
        if self._cancelled:
            raise CancelledError("operation cancelled")
