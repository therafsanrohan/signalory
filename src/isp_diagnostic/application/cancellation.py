"""Cooperative thread-safe cancellation token implementation."""

import threading


class ThreadSafeCancellationToken:
    """Thread-safe cancellation token satisfying `CancellationToken` protocol."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        """Signal cancellation to all observers."""
        self._event.set()

    def is_cancelled(self) -> bool:
        """Return True if cancellation has been requested."""
        return self._event.is_set()
