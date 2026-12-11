import math
import threading
import time
from typing import Final

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.errors import RunCancelledError

STOP_CHECK_SECONDS: Final[float] = 0.1
MAX_WAIT_STEPS: Final[int] = 100_000


class SignInGate:
    """Holds a run while the user signs in, and lets it go on when they say so.

    Safe to use from two threads: the run waits on its own thread, and the window opens
    the gate from its own. The wait looks at the run's ``CancelFlag`` every
    ``STOP_CHECK_SECONDS``, so Stop ends it within that time, the way ``CancelFlag.wait``
    ends a pause. The wait is bounded twice: by the timeout on a monotonic clock, and by
    ``MAX_WAIT_STEPS`` steps.

    Attributes:
        is_open: Whether the gate has been opened.
    """

    def __init__(self) -> None:
        """Create a closed gate."""
        self._opened: Final[threading.Event] = threading.Event()

    @property
    def is_open(self) -> bool:
        """Whether the gate has been opened."""
        return self._opened.is_set()

    def open(self) -> None:
        """Let the run go on; a wait under way ends at once and a later one does not wait."""
        self._opened.set()

    def wait(self, cancel: CancelFlag, timeout_seconds: float) -> bool:
        """Wait until the gate is opened, the time is up, or the run is stopped.

        Args:
            cancel: The run's stop request, looked at every ``STOP_CHECK_SECONDS``.
            timeout_seconds: Longest wait, in seconds; positive and finite.

        Returns:
            True when the gate is open (at once if it already was), False when the time
            is up first.

        Raises:
            ValueError: If ``timeout_seconds`` is not positive and finite.
            RunCancelledError: If the run is stopped before the gate opens.
        """
        if not (math.isfinite(timeout_seconds) and timeout_seconds > 0):
            raise ValueError(f"timeout_seconds must be positive and finite, got {timeout_seconds}")
        deadline = time.monotonic() + timeout_seconds
        for _ in range(MAX_WAIT_STEPS):
            if cancel.is_cancelled:
                raise RunCancelledError("stopped while waiting for the user to sign in")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return self._opened.is_set()
            if self._opened.wait(min(STOP_CHECK_SECONDS, remaining)):
                return True
        return self._opened.is_set()
