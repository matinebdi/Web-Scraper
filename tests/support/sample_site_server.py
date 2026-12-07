import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Final

from tests.support.site_settings import SiteSettings

SITE_HOST: Final[str] = "127.0.0.1"
OTHER_HOST: Final[str] = "localhost"
IPV6_LOOPBACK: Final[str] = "::1"
LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset({SITE_HOST, IPV6_LOOPBACK})


class SampleSiteServer(ThreadingHTTPServer):
    """One listening loopback socket of the sample site.

    It hands its settings and its data folder to every request it accepts, and
    answers each request on its own daemon thread. A client that hangs up before
    the answer is sent (a test whose timeout ran out, Chrome leaving a page) is
    not reported; any other error inside a request is printed as usual.

    Attributes:
        address_family: IPv4 or IPv6, matching the host the socket is bound to.
    """

    daemon_threads = True
    allow_reuse_address = False

    def __init__(
        self,
        address: tuple[str, int],
        handler_class: type[BaseHTTPRequestHandler],
        settings: SiteSettings,
        folder: Path,
    ) -> None:
        """Bind and listen on a loopback address.

        Args:
            address: Loopback host (``127.0.0.1`` or ``::1``) and port; port 0 picks a free one.
            handler_class: Class that answers each request.
            settings: Settings and hit record shared by every socket of the site.
            folder: Resolved folder the static files are served from.

        Raises:
            ValueError: If the host is not a loopback address or the folder does not exist.
            OSError: If the address cannot be bound.
        """
        host = address[0]
        if host not in LOOPBACK_HOSTS:
            raise ValueError(f"the sample site only listens on loopback, got {host!r}")
        if not folder.is_dir():
            raise ValueError(f"site folder does not exist: {folder}")
        self.address_family = socket.AF_INET6 if host == IPV6_LOOPBACK else socket.AF_INET
        self._settings: Final[SiteSettings] = settings
        self._folder: Final[Path] = folder
        self._closing: Final[threading.Event] = threading.Event()
        super().__init__(address, handler_class)

    @property
    def settings(self) -> SiteSettings:
        """Settings and hit record shared by every socket of the site."""
        return self._settings

    @property
    def folder(self) -> Path:
        """Resolved folder the static files are served from."""
        return self._folder

    @property
    def port(self) -> int:
        """Port the socket listens on."""
        return int(self.server_address[1])

    def url(self, path: str) -> str:
        """Build the address of a path on the site, using host ``127.0.0.1``.

        Args:
            path: Path starting with ``/``, optionally with a query string.

        Returns:
            The absolute ``http://127.0.0.1:<port><path>`` address.

        Raises:
            ValueError: If ``path`` does not start with ``/``.
        """
        return self._address(SITE_HOST, path)

    def other_host_url(self, path: str) -> str:
        """Build the address of a path on the site, using host ``localhost``.

        Args:
            path: Path starting with ``/``, optionally with a query string.

        Returns:
            The absolute ``http://localhost:<port><path>`` address.

        Raises:
            ValueError: If ``path`` does not start with ``/``.
        """
        return self._address(OTHER_HOST, path)

    def pause(self, seconds: float) -> bool:
        """Wait inside a request, ending early when the site is stopping.

        Args:
            seconds: Longest time to wait.

        Returns:
            True when the site began stopping during the wait, so no answer should be sent.
        """
        return self._closing.wait(seconds)

    def begin_closing(self) -> None:
        """Wake every request that is waiting in ``pause()``."""
        self._closing.set()

    def handle_error(
        self, request: socket.socket | tuple[bytes, socket.socket], client_address: Any
    ) -> None:
        """Report an error raised while a request was answered, unless the client hung up.

        Args:
            request: Connection the error happened on.
            client_address: Address of the client.
        """
        if isinstance(sys.exception(), ConnectionError):
            return
        super().handle_error(request, client_address)

    def _address(self, host: str, path: str) -> str:
        """Join a host, this socket's port and a path into an absolute address."""
        if not path.startswith("/"):
            raise ValueError(f"path must start with '/', got {path!r}")
        return f"http://{host}:{self.port}{path}"
