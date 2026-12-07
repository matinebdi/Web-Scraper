import threading
from typing import Final

from scrapelab.core.limits import MAX_DELAY_SECONDS


class CancelFlag:
    """Carries a stop request from the window to the running crawl.

    Safe to share between threads: one thread may call ``cancel()`` while another is
    inside ``wait()``, which then returns at once.

    Attributes:
        is_cancelled: Whether a stop was requested.
    """

    def __init__(self) -> None:
        """Create a flag that has not been raised."""
        self._event: Final[threading.Event] = threading.Event()

    @property
    def is_cancelled(self) -> bool:
        """Whether a stop was requested."""
        return self._event.is_set()

    def cancel(self) -> None:
        """Ask the run to stop at its next check; calling it again changes nothing."""
        self._event.set()

    def wait(self, seconds: float) -> bool:
        """Pause for the politeness delay, ending early if the run is cancelled.

        Args:
            seconds: Longest pause, in seconds, between 0 and ``MAX_DELAY_SECONDS``.

        Returns:
            True as soon as the run is cancelled (at once if it already was), False when the
            full pause passed without a stop request.

        Raises:
            ValueError: If ``seconds`` is negative, above ``MAX_DELAY_SECONDS`` or not a number.
        """
        if not 0 <= seconds <= MAX_DELAY_SECONDS:
            raise ValueError(f"seconds must be between 0 and {MAX_DELAY_SECONDS}, got {seconds}")
        return self._event.wait(seconds)
