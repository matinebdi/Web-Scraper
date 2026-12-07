import logging
import math
import socket
import sys
import threading
import time
from contextvars import ContextVar, Token
from types import TracebackType
from typing import Final

from urllib3.connection import HTTPConnection

from scrapelab.core.crawl.cancel_flag import CancelFlag

WATCH_STEP_SECONDS: Final[float] = 0.05
WATCHER_JOIN_SECONDS: Final[float] = 1.0
WATCHER_THREAD_NAME: Final[str] = "scrapelab-request-guard"
# Windows does not wake a thread waiting on a socket that is shut down; closing it does.
CLOSE_TO_WAKE: Final[bool] = sys.platform == "win32"
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)
ACTIVE_GUARD: Final[ContextVar["RequestGuard | None"]] = ContextVar(
    "scrapelab_active_request_guard", default=None
)


class RequestGuard:
    """Holds one HTTP request to its deadline and to the run's stop request.

    A blocking ``requests`` call cannot be interrupted from Python: a server that sends
    one header byte a second, or ``100 Continue`` lines without end, keeps every single
    read inside the socket timeout and so holds the call as long as it likes. The guard
    is the way out. It is a context manager wrapped around one request and the reading
    of its answer (one redirect hop). On entry it becomes the active guard of the
    calling thread (``ACTIVE_GUARD``), and the connection pools of ``GuardedAdapter``
    hand it every connection the request takes on that thread. A watcher thread looks
    every ``WATCH_STEP_SECONDS``; once ``timeout_seconds`` have passed since entry, or
    the run's ``CancelFlag`` is raised, it cuts the connection: it shuts the socket
    down, and on Windows (``CLOSE_TO_WAKE``), where a shut-down socket does not wake a
    waiting thread, it also takes the operating-system handle away from the socket
    object and closes it. Whatever the calling thread is waiting for (the status line,
    ``100 Continue`` lines, the headers, the body) then ends at once with an error. The
    caller tells the two causes apart with ``tripped``, ``expired`` and the flag. On
    exit the watcher is stopped and joined, waiting at most ``WATCHER_JOIN_SECONDS``.

    The connection object itself stays with its owner, ``urllib3``, which discards a
    broken connection and opens a new one for the next request, so the session keeps
    working. A socket whose handle was taken away has none left to close twice.

    Three waits cannot be cut, because the guard has no socket to cut yet: looking up
    the host name; the connection attempt, which ends at its own connect timeout (the
    request's timeout) and whose socket is cut as soon as it returns; and the TLS
    handshake, whose every read is bounded by that timeout.

    A guard is used once, by one thread.

    Attributes:
        tripped: Whether the watcher has cut the request, because its time ran out or
            the run was stopped.
        expired: Whether ``timeout_seconds`` have passed since the guard was entered.
    """

    def __init__(self, cancel: CancelFlag, timeout_seconds: float) -> None:
        """Create a guard for one request; nothing is watched until it is entered.

        Args:
            cancel: The run's stop request.
            timeout_seconds: Longest time the request may take in all, from entering the
                guard to the last byte of the answer, in seconds. Positive and finite.

        Raises:
            ValueError: If ``timeout_seconds`` is not positive and finite.
        """
        if not (math.isfinite(timeout_seconds) and timeout_seconds > 0):
            raise ValueError(f"timeout_seconds must be positive and finite, got {timeout_seconds}")
        self._cancel: Final[CancelFlag] = cancel
        self._timeout_seconds: Final[float] = timeout_seconds
        # Time out first, then at most one more timeout for a connection attempt to return.
        self._max_steps: Final[int] = 2 * math.ceil(timeout_seconds / WATCH_STEP_SECONDS) + 1
        self._lock: Final[threading.Lock] = threading.Lock()
        self._finished: Final[threading.Event] = threading.Event()
        self._tripped: Final[threading.Event] = threading.Event()
        self._watcher: Final[threading.Thread] = threading.Thread(
            target=self._watch, name=WATCHER_THREAD_NAME, daemon=True
        )
        self._deadline: float = math.inf
        self._connection: HTTPConnection | None = None
        self._cut_socket: socket.socket | None = None
        self._token: Token[RequestGuard | None] | None = None

    @property
    def tripped(self) -> bool:
        """Whether the watcher has cut the request, because its time ran out or the run was stopped."""
        return self._tripped.is_set()

    @property
    def expired(self) -> bool:
        """Whether ``timeout_seconds`` have passed since the guard was entered."""
        return time.monotonic() >= self._deadline

    def __enter__(self) -> "RequestGuard":
        """Start the clock and the watcher, and become the calling thread's active guard.

        Returns:
            This guard.

        Raises:
            RuntimeError: If the guard was entered before.
        """
        if self._token is not None or self._finished.is_set():
            raise RuntimeError("a request guard can be used only once")
        self._deadline = time.monotonic() + self._timeout_seconds
        self._token = ACTIVE_GUARD.set(self)
        self._watcher.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Stop the watcher, wait for it, and stop being the active guard.

        Args:
            exc_type: Type of the exception that ends the block, or None.
            exc_value: The exception that ends the block, or None.
            traceback: Its traceback, or None.
        """
        self._finished.set()
        self._watcher.join(WATCHER_JOIN_SECONDS)
        if self._watcher.is_alive():
            LOGGER.warning("the request watcher did not stop within %s s", WATCHER_JOIN_SECONDS)
        if self._token is not None:
            ACTIVE_GUARD.reset(self._token)

    def attach(self, connection: object) -> None:
        """Watch the connection the request is about to use.

        Called by the guarded connection pools on the calling thread, before the
        connection is used. If the guard has already tripped, the connection is cut at
        once.

        Args:
            connection: The connection taken from the pool, connected or not yet.

        Raises:
            TypeError: If the connection is not a ``urllib3`` HTTP connection.
        """
        if not isinstance(connection, HTTPConnection):
            raise TypeError(f"cannot watch a {type(connection).__name__}")
        with self._lock:
            self._connection = connection
        if self._tripped.is_set():
            self._cut()

    def _watch(self) -> None:
        """Wait for the end of the request, cutting it once its time is up or Stop is pressed.

        After tripping, the watcher keeps cutting until the request ends, so a socket
        that appears only when a connection attempt returns is shut down as well.
        """
        for _ in range(self._max_steps):
            if self._finished.wait(WATCH_STEP_SECONDS):
                return
            if self._cancel.is_cancelled or self.expired:
                self._tripped.set()
            if self._tripped.is_set():
                self._cut()
        LOGGER.warning("a request was still running %s steps after it was cut", self._max_steps)

    def _cut(self) -> None:
        """Cut the current socket of the watched connection, once per socket."""
        with self._lock:
            connection = self._connection
            current = None if connection is None else connection.sock
            if current is None or current is self._cut_socket:
                return
            self._cut_socket = current
            try:
                # The plain socket's shutdown also ends a TLS read, without unwrapping it.
                socket.socket.shutdown(current, socket.SHUT_RDWR)
            except OSError as error:
                LOGGER.debug("the socket was already closed when it was cut: %s", error)
            if CLOSE_TO_WAKE:
                self._close_handle(current)

    def _close_handle(self, current: socket.socket) -> None:
        """Take the operating-system handle away from a socket and close it.

        The socket object is left without a handle, so its owner's later ``close()``
        closes nothing twice.
        """
        handle = socket.socket.detach(current)
        if handle >= 0:
            socket.close(handle)
