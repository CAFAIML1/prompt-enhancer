"""Cooperative cancellation token that can immediately close active HTTP sockets."""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Callable


class RequestCancelledError(RuntimeError):
    """Raised when an in-flight operation is cancelled locally."""


class CancellationToken:
    """Thread-safe cancellation signal supporting closer callbacks (e.g. ``client.close``)."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._closers: list[Callable[[], None]] = []

    @property
    def is_cancelled(self) -> bool:
        """Return True if :meth:`cancel` has been called."""
        return self._event.is_set()

    def register_closer(self, closer: Callable[[], None]) -> None:
        """Register a callback invoked when cancellation is triggered.

        If the token is already cancelled, ``closer`` is invoked immediately and
        :class:`RequestCancelledError` is raised.
        """
        invoke_now = False
        with self._lock:
            if self._event.is_set():
                invoke_now = True
            else:
                self._closers.append(closer)
        if invoke_now:
            with contextlib.suppress(Exception):
                closer()
            raise RequestCancelledError("Request cancelled.")

    def unregister_closer(self, closer: Callable[[], None]) -> None:
        """Remove a previously registered closer callback, if present."""
        with self._lock:
            with contextlib.suppress(ValueError):
                self._closers.remove(closer)

    def cancel(self) -> None:
        """Signal cancellation and invoke all registered closer callbacks."""
        with self._lock:
            if self._event.is_set():
                return
            self._event.set()
            closers = list(self._closers)
            self._closers.clear()
        for closer in closers:
            with contextlib.suppress(Exception):
                closer()

    def raise_if_cancelled(self) -> None:
        """Raise :class:`RequestCancelledError` if this token has been cancelled."""
        if self._event.is_set():
            raise RequestCancelledError("Request cancelled.")

    def wait(self, timeout: float) -> bool:
        """Sleep up to ``timeout`` seconds, returning True immediately if cancelled."""
        return self._event.wait(timeout)
