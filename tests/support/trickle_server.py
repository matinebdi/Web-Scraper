import socketserver
import threading
import time
from typing import Final

from tests.support.trickle_mode import TrickleMode

TRICKLE_HOST: Final[str] = "127.0.0.1"
MAX_RECORDS: Final[int] = 1_000
MAX_WAIT_ROUNDS: Final[int] = 1_000
POLL_INTERVAL_SECONDS: Final[float] = 0.05
STOP_TIMEOUT_SECONDS: Final[float] = 5.0


class TrickleServer(socketserver.ThreadingTCPServer):
    """A raw HTTP server on ``127.0.0.1`` that answers every request too slowly.

    It stands for a hostile or broken site in tests of the request deadline and of
    Stop. Each connection is answered on its own daemon thread by the handler class it
    is given (``TrickleHandler``), the way the current ``TrickleMode`` says, for at most
    a declared number of steps. The server records the request line of every request
    and counts the connections the client hung up on, which is how a test proves the
    client closed its socket instead of leaving the server talking.

    Call ``start()`` before use and ``stop()`` at the end.

    Attributes:
        mode: How the next requests are answered.
        request_lines: The first line of every request received, oldest first.
        hangups: Connections the client closed while the server was still answering.
        is_stopping: Whether ``stop()`` has begun, so answers should end.
    """

    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, handler_class: type[socketserver.BaseRequestHandler]) -> None:
        """Bind a free port on ``127.0.0.1``; nothing is answered until ``start()``.

        Args:
            handler_class: Class that answers each connection.

        Raises:
            OSError: If no port can be bound.
        """
        self._lock: Final[threading.Lock] = threading.Lock()
        self._changed: Final[threading.Condition] = threading.Condition(self._lock)
        self._stopping: Final[threading.Event] = threading.Event()
        self._request_lines: Final[list[str]] = []
        self._mode: TrickleMode = TrickleMode.HEADER_BYTES
        self._hangups: int = 0
        self._thread: threading.Thread | None = None
        super().__init__((TRICKLE_HOST, 0), handler_class)

    @property
    def mode(self) -> TrickleMode:
        """How the next requests are answered."""
        with self._lock:
            return self._mode

    @property
    def request_lines(self) -> tuple[str, ...]:
        """The first line of every request received, oldest first."""
        with self._lock:
            return tuple(self._request_lines)

    @property
    def hangups(self) -> int:
        """Connections the client closed while the server was still answering."""
        with self._lock:
            return self._hangups

    @property
    def is_stopping(self) -> bool:
        """Whether ``stop()`` has begun, so answers should end."""
        return self._stopping.is_set()

    def set_mode(self, mode: TrickleMode) -> None:
        """Choose how the next requests are answered.

        Args:
            mode: The answer to give.
        """
        with self._lock:
            self._mode = mode

    def url(self, path: str) -> str:
        """Build the address of a path on this server.

        Args:
            path: Path starting with ``/``.

        Returns:
            The absolute ``http://127.0.0.1:<port><path>`` address.

        Raises:
            ValueError: If ``path`` does not start with ``/``.
        """
        if not path.startswith("/"):
            raise ValueError(f"path must start with '/', got {path!r}")
        return f"http://{TRICKLE_HOST}:{self.server_address[1]}{path}"

    def start(self) -> None:
        """Answer connections on a background thread.

        Raises:
            RuntimeError: If the server was started before.
        """
        if self._thread is not None:
            raise RuntimeError("the trickle server was already started")
        thread = threading.Thread(
            target=self.serve_forever,
            kwargs={"poll_interval": POLL_INTERVAL_SECONDS},
            name="trickle-server",
            daemon=True,
        )
        thread.start()
        self._thread = thread

    def stop(self) -> None:
        """End every answer, stop listening and wait for the serving thread.

        Raises:
            RuntimeError: If the server is not running, or its thread is still alive after
                ``STOP_TIMEOUT_SECONDS``.
        """
        thread = self._thread
        if thread is None:
            raise RuntimeError("the trickle server is not running")
        self._stopping.set()
        self.shutdown()
        self.server_close()
        thread.join(STOP_TIMEOUT_SECONDS)
        if thread.is_alive():
            raise RuntimeError(f"the trickle server still runs after {STOP_TIMEOUT_SECONDS} s")

    def record_request(self, line: str) -> None:
        """Remember the first line of a request.

        Args:
            line: The request line, such as ``GET /index.html HTTP/1.1``.

        Raises:
            RuntimeError: If ``MAX_RECORDS`` requests were recorded already.
        """
        with self._lock:
            if len(self._request_lines) >= MAX_RECORDS:
                raise RuntimeError(f"more than {MAX_RECORDS} requests")
            self._request_lines.append(line)

    def record_hangup(self) -> None:
        """Count one connection the client closed while it was being answered."""
        with self._changed:
            self._hangups += 1
            self._changed.notify_all()

    def wait_for_hangups(self, count: int, seconds: float) -> bool:
        """Wait until the client has hung up on at least ``count`` connections.

        Args:
            count: Connections that must have been closed by the client.
            seconds: Longest wait.

        Returns:
            True as soon as that many hang-ups were counted, False when the wait ran out.
        """
        deadline = time.monotonic() + seconds
        with self._changed:
            for _ in range(MAX_WAIT_ROUNDS):
                remaining = deadline - time.monotonic()
                if self._hangups >= count or remaining <= 0:
                    break
                self._changed.wait(remaining)
            return self._hangups >= count
