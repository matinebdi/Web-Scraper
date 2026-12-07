import threading
from typing import Final

from scrapelab.core.limits import MAX_RESPONSE_BYTES
from tests.support.robots_mode import RobotsMode

MAX_HITS: Final[int] = 10_000
MAX_WAIT_SECONDS: Final[float] = 30.0
DEFAULT_SLOW_SECONDS: Final[float] = 2.0
DEFAULT_ROBOTS_DELAY_SECONDS: Final[float] = 2.0
DEFAULT_TRICKLE_SECONDS: Final[float] = 2.0
DEFAULT_BIG_BYTES: Final[int] = MAX_RESPONSE_BYTES + 1
MAX_BIG_BYTES: Final[int] = 10 * MAX_RESPONSE_BYTES


class SiteSettings:
    """What the current test chose for the sample site, and every path the site was asked for.

    Request threads read and write it while the test thread changes it, so every
    access goes through one lock. ``reset()`` brings back the defaults declared at
    the top of this file.
    """

    def __init__(self) -> None:
        """Create settings that hold the defaults and no hits."""
        self._lock: Final[threading.Lock] = threading.Lock()
        self._hits: Final[list[str]] = []
        self._robots_mode: RobotsMode = RobotsMode.FILE
        self._robots_delay_seconds: float = DEFAULT_ROBOTS_DELAY_SECONDS
        self._slow_seconds: float = DEFAULT_SLOW_SECONDS
        self._trickle_seconds: float = DEFAULT_TRICKLE_SECONDS
        self._big_bytes: int = DEFAULT_BIG_BYTES

    @property
    def hits(self) -> tuple[str, ...]:
        """Path of every request received, oldest first, without the query string."""
        with self._lock:
            return tuple(self._hits)

    @property
    def robots_mode(self) -> RobotsMode:
        """How ``/robots.txt`` is answered."""
        with self._lock:
            return self._robots_mode

    @property
    def robots_delay_seconds(self) -> float:
        """How long ``/robots.txt`` waits before answering in ``RobotsMode.SLOW``."""
        with self._lock:
            return self._robots_delay_seconds

    @property
    def slow_seconds(self) -> float:
        """How long the ``/slow`` route waits before answering."""
        with self._lock:
            return self._slow_seconds

    @property
    def trickle_seconds(self) -> float:
        """How long ``/trickle`` and ``RobotsMode.TRICKLE`` take to send their whole body."""
        with self._lock:
            return self._trickle_seconds

    @property
    def big_bytes(self) -> int:
        """Exact size of the body the ``/big`` routes send, in bytes."""
        with self._lock:
            return self._big_bytes

    def record_hit(self, path: str) -> None:
        """Remember that a request for a path arrived.

        Args:
            path: Path part of the request target, still percent-encoded.

        Raises:
            RuntimeError: If ``MAX_HITS`` requests were already recorded since the last reset.
        """
        with self._lock:
            if len(self._hits) >= MAX_HITS:
                raise RuntimeError(f"more than {MAX_HITS} requests since the last reset")
            self._hits.append(path)

    def clear_hits(self) -> None:
        """Forget every recorded request."""
        with self._lock:
            self._hits.clear()

    def set_robots_mode(
        self, mode: RobotsMode, delay_seconds: float = DEFAULT_ROBOTS_DELAY_SECONDS
    ) -> None:
        """Choose how ``/robots.txt`` is answered.

        Args:
            mode: The answer to give.
            delay_seconds: Wait before answering, used only by ``RobotsMode.SLOW``.
                Choose it longer than the client timeout under test. Must be
                positive and at most ``MAX_WAIT_SECONDS``.

        Raises:
            ValueError: If ``delay_seconds`` is out of range.
        """
        self._check_wait(delay_seconds)
        with self._lock:
            self._robots_mode = mode
            self._robots_delay_seconds = delay_seconds

    def set_slow_seconds(self, seconds: float) -> None:
        """Choose how long the ``/slow`` route waits before answering.

        Args:
            seconds: Wait before answering. Must be positive and at most ``MAX_WAIT_SECONDS``.

        Raises:
            ValueError: If ``seconds`` is out of range.
        """
        self._check_wait(seconds)
        with self._lock:
            self._slow_seconds = seconds

    def set_trickle_seconds(self, seconds: float) -> None:
        """Choose how long the trickling answers take to send their whole body.

        Args:
            seconds: Time from the headers to the last byte. Must be positive and at most
                ``MAX_WAIT_SECONDS``.

        Raises:
            ValueError: If ``seconds`` is out of range.
        """
        self._check_wait(seconds)
        with self._lock:
            self._trickle_seconds = seconds

    def set_big_bytes(self, size: int) -> None:
        """Choose the size of the body the ``/big`` routes send.

        Args:
            size: Body size in bytes, from 1 to ``MAX_BIG_BYTES``.

        Raises:
            ValueError: If ``size`` is out of range.
        """
        if not 1 <= size <= MAX_BIG_BYTES:
            raise ValueError(f"size must be between 1 and {MAX_BIG_BYTES}, got {size}")
        with self._lock:
            self._big_bytes = size

    def reset(self) -> None:
        """Bring back every default and forget every recorded request."""
        with self._lock:
            self._hits.clear()
            self._robots_mode = RobotsMode.FILE
            self._robots_delay_seconds = DEFAULT_ROBOTS_DELAY_SECONDS
            self._slow_seconds = DEFAULT_SLOW_SECONDS
            self._trickle_seconds = DEFAULT_TRICKLE_SECONDS
            self._big_bytes = DEFAULT_BIG_BYTES

    @staticmethod
    def _check_wait(seconds: float) -> None:
        """Reject a wait that is not positive or longer than ``MAX_WAIT_SECONDS``."""
        if not 0 < seconds <= MAX_WAIT_SECONDS:
            raise ValueError(f"wait must be in (0, {MAX_WAIT_SECONDS}] seconds, got {seconds}")
