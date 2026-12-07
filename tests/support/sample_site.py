import logging
import socket
import threading
from pathlib import Path
from typing import Final

from tests.support.robots_mode import RobotsMode
from tests.support.sample_site_handler import SampleSiteHandler
from tests.support.sample_site_server import IPV6_LOOPBACK, SITE_HOST, SampleSiteServer
from tests.support.site_settings import DEFAULT_ROBOTS_DELAY_SECONDS, SiteSettings

SITE_FOLDER: Final[Path] = Path(__file__).resolve().parent.parent / "data" / "site"
STOP_TIMEOUT_SECONDS: Final[float] = 5.0
POLL_INTERVAL_SECONDS: Final[float] = 0.05
MAX_BIND_ATTEMPTS: Final[int] = 5
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class SampleSite:
    """A small website on the loopback interface for tests that need real HTTP.

    Static files come from ``tests/data/site``; the dynamic routes (redirects, slow,
    trickling, error, big, non-HTML and differently encoded answers, and the
    ``/robots.txt`` modes) are listed on ``SampleSiteHandler``. The site listens on
    ``127.0.0.1`` at a free port and also on ``::1`` at the same port, so
    ``other_host_url()`` (host ``localhost``) answers at once instead of after the
    two-second IPv6 retry Windows makes when nothing listens there. Both names reach
    the same files, settings and hit record, which is how a test sees a different host
    without leaving the machine.

    Call ``start()`` before use and ``stop()`` at the end. Settings changed by a test
    stay until ``reset()``.
    """

    def __init__(self, folder: Path = SITE_FOLDER) -> None:
        """Prepare a site; nothing listens until ``start()``.

        Args:
            folder: Folder the static files are served from. No request can read
                anything outside it.

        Raises:
            ValueError: If the folder does not exist.
        """
        resolved = folder.resolve()
        if not resolved.is_dir():
            raise ValueError(f"site folder does not exist: {resolved}")
        self._folder: Final[Path] = resolved
        self._settings: Final[SiteSettings] = SiteSettings()
        self._servers: tuple[SampleSiteServer, ...] = ()
        self._threads: tuple[threading.Thread, ...] = ()

    @property
    def is_running(self) -> bool:
        """Whether the site is listening."""
        return bool(self._servers)

    @property
    def port(self) -> int:
        """Port the site listens on, for both host names."""
        return self._primary().port

    @property
    def hits(self) -> tuple[str, ...]:
        """Path of every request received since the last reset, oldest first.

        Paths are as sent (still percent-encoded) and without the query string.
        Requests through both host names are recorded here, and a request is
        recorded before it is answered, also when it is refused with 404.
        """
        return self._settings.hits

    def start(self) -> None:
        """Bind the sockets and answer requests on background threads.

        Raises:
            RuntimeError: If the site is already running.
            OSError: If no free port can be bound on ``127.0.0.1``.
        """
        if self._servers:
            raise RuntimeError("the sample site is already running")
        servers = self._bind()
        threads = tuple(
            threading.Thread(
                target=server.serve_forever,
                kwargs={"poll_interval": POLL_INTERVAL_SECONDS},
                name=f"sample-site-{index}",
                daemon=True,
            )
            for index, server in enumerate(servers)
        )
        for thread in threads:
            thread.start()
        self._servers = servers
        self._threads = threads

    def stop(self) -> None:
        """Stop listening, wake waiting requests and wait for the server threads.

        Raises:
            RuntimeError: If the site is not running, or a server thread is still
                alive after ``STOP_TIMEOUT_SECONDS``.
        """
        if not self._servers:
            raise RuntimeError("the sample site is not running")
        servers, threads = self._servers, self._threads
        self._servers, self._threads = (), ()
        for server in servers:
            server.begin_closing()
            server.shutdown()
            server.server_close()
        for thread in threads:
            thread.join(STOP_TIMEOUT_SECONDS)
        stuck = [thread.name for thread in threads if thread.is_alive()]
        if stuck:
            raise RuntimeError(f"still running after {STOP_TIMEOUT_SECONDS} s: {stuck}")

    def url(self, path: str) -> str:
        """Build the address of a path on the site, using host ``127.0.0.1``.

        Args:
            path: Path starting with ``/``, optionally with a query string.

        Returns:
            The absolute ``http://127.0.0.1:<port><path>`` address.

        Raises:
            RuntimeError: If the site is not running.
            ValueError: If ``path`` does not start with ``/``.
        """
        return self._primary().url(path)

    def other_host_url(self, path: str) -> str:
        """Build the address of a path on the same server, using host ``localhost``.

        To the application's same-site policy this is a different host, so it stands
        in for an off-site address without any network access.

        Args:
            path: Path starting with ``/``, optionally with a query string.

        Returns:
            The absolute ``http://localhost:<port><path>`` address.

        Raises:
            RuntimeError: If the site is not running.
            ValueError: If ``path`` does not start with ``/``.
        """
        return self._primary().other_host_url(path)

    def clear_hits(self) -> None:
        """Forget every recorded request, keeping the other settings."""
        self._settings.clear_hits()

    def set_robots_mode(
        self, mode: RobotsMode, delay_seconds: float = DEFAULT_ROBOTS_DELAY_SECONDS
    ) -> None:
        """Choose how ``/robots.txt`` is answered until the next reset.

        Args:
            mode: The answer to give.
            delay_seconds: Wait before answering, used only by ``RobotsMode.SLOW``.
                Choose it longer than the client timeout under test, at most 30 s.

        Raises:
            ValueError: If ``delay_seconds`` is not positive or longer than 30 s.
        """
        self._settings.set_robots_mode(mode, delay_seconds)

    def set_slow_seconds(self, seconds: float) -> None:
        """Choose how long ``/slow`` waits before answering, until the next reset.

        The default is 2 s; a test that only needs the wait to outlast its timeout
        can pass a shorter timeout instead of a longer wait.

        Args:
            seconds: Wait before answering, positive and at most 30 s.

        Raises:
            ValueError: If ``seconds`` is out of range.
        """
        self._settings.set_slow_seconds(seconds)

    def set_trickle_seconds(self, seconds: float) -> None:
        """Choose how long ``/trickle`` and ``RobotsMode.TRICKLE`` take, until the next reset.

        The default is 2 s. The pieces of the body come every
        ``TRICKLE_STEP_SECONDS``, far apart from no client timeout, so only a limit on
        the total time of an answer ends the wait early.

        Args:
            seconds: Time from the headers to the last byte, positive and at most 30 s.

        Raises:
            ValueError: If ``seconds`` is out of range.
        """
        self._settings.set_trickle_seconds(seconds)

    def set_big_bytes(self, size: int) -> None:
        """Choose the body size of ``/big`` and ``/big/unsized``, until the next reset.

        The default is ``MAX_RESPONSE_BYTES + 1``, one byte over the application's limit.

        Args:
            size: Body size in bytes, from 1 to ``10 * MAX_RESPONSE_BYTES``.

        Raises:
            ValueError: If ``size`` is out of range.
        """
        self._settings.set_big_bytes(size)

    def reset(self) -> None:
        """Bring back every default setting and forget every recorded request."""
        self._settings.reset()

    def _primary(self) -> SampleSiteServer:
        """The IPv4 server, which every address is built from."""
        if not self._servers:
            raise RuntimeError("the sample site is not running; call start() first")
        return self._servers[0]

    def _bind(self) -> tuple[SampleSiteServer, ...]:
        """Bind ``127.0.0.1`` on a free port and, where possible, ``::1`` on the same port.

        When ``::1`` cannot be bound after ``MAX_BIND_ATTEMPTS`` ports, the site runs
        on IPv4 alone and says so in the log: ``localhost`` still works, only slower.
        """
        if not socket.has_ipv6:
            return (self._server(SITE_HOST, 0),)
        last_error: OSError | None = None
        for _ in range(MAX_BIND_ATTEMPTS):
            primary = self._server(SITE_HOST, 0)
            try:
                return (primary, self._server(IPV6_LOOPBACK, primary.port))
            except OSError as error:
                primary.server_close()
                last_error = error
        LOGGER.warning("serving on %s only; %s failed: %s", SITE_HOST, IPV6_LOOPBACK, last_error)
        return (self._server(SITE_HOST, 0),)

    def _server(self, host: str, port: int) -> SampleSiteServer:
        """Create one listening socket that shares this site's settings and folder."""
        return SampleSiteServer((host, port), SampleSiteHandler, self._settings, self._folder)
