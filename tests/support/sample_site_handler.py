from collections.abc import Mapping
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final
from urllib.parse import unquote, urlsplit

from tests.support.robots_mode import RobotsMode
from tests.support.sample_site_server import SampleSiteServer

INDEX_FILE: Final[str] = "index.html"
ROBOTS_PATH: Final[str] = "/robots.txt"
HOME_PATH: Final[str] = "/index.html"
CHAIN_STEP_PATH: Final[str] = "/redirect/chain/step-2"
LOOP_PATH: Final[str] = "/redirect/loop"
HTML_TYPE: Final[str] = "text/html; charset=utf-8"
BINARY_TYPE: Final[str] = "application/octet-stream"
CONTENT_TYPES: Final[Mapping[str, str]] = MappingProxyType(
    {
        ".html": HTML_TYPE,
        ".txt": "text/plain; charset=utf-8",
        ".svg": "image/svg+xml",
        ".json": "application/json",
    }
)
BIG_CHUNK: Final[bytes] = b"<p>filler line for the big page</p>\n" * 2048
NOT_HTML_BODY: Final[bytes] = bytes(range(64))
STATUS_PAGE: Final[str] = (
    '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{code} {phrase}</title>'
    "</head><body><h1>{code} {phrase}</h1></body></html>"
)


class SampleSiteHandler(BaseHTTPRequestHandler):
    """Answers one GET request to the sample site.

    Every request is first recorded in the site's hits. Dynamic routes:

    - ``/robots.txt``: the data file, 404, 503 or a slow answer, as ``RobotsMode`` says.
    - ``/redirect/inside``: 302 to ``/index.html``.
    - ``/redirect/chain``: 302 to ``/redirect/chain/step-2``, which 302s to ``/index.html``.
    - ``/redirect/outside``: 302 to ``http://localhost:<port>/index.html``.
    - ``/redirect/loop``: 302 to itself.
    - ``/slow``: ``index.html`` after the configured wait.
    - ``/error/503``: 503. ``/missing``: 404.
    - ``/big``: an HTML body of the configured size with a Content-Length header.
    - ``/big/unsized``: the same body without Content-Length; the connection close ends it.
    - ``/not-html``: a small ``application/octet-stream`` body.

    Any other path is a file below the site folder (``/`` and folders mean their
    ``index.html``); a path that leaves that folder, or names no file, gets 404.
    Location headers of redirects inside the site are relative paths. Every answer
    carries ``Cache-Control: no-store`` so Chrome never reuses one between tests.
    """

    def do_GET(self) -> None:  # noqa: N802 - name fixed by BaseHTTPRequestHandler
        """Record the request, then answer it from a route or a file."""
        path = urlsplit(self.path).path
        server = self._site_server()
        settings = server.settings
        settings.record_hit(path)
        self._dispatch(path, server)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - signature of the base class
        """Say nothing, so the test output stays clean.

        Args:
            format: Message template the base class would print.
            *args: Values for the template.
        """

    def _site_server(self) -> SampleSiteServer:
        """The server that accepted this request."""
        server = self.server
        if not isinstance(server, SampleSiteServer):
            raise TypeError(f"SampleSiteHandler needs a SampleSiteServer, got {type(server)}")
        return server

    def _dispatch(self, path: str, server: SampleSiteServer) -> None:
        """Send the answer that belongs to a path."""
        settings = server.settings
        match path:
            case "/robots.txt":
                self._send_robots(server)
            case "/redirect/inside" | "/redirect/chain/step-2":
                self._send_redirect(HOME_PATH)
            case "/redirect/chain":
                self._send_redirect(CHAIN_STEP_PATH)
            case "/redirect/outside":
                self._send_redirect(server.other_host_url(HOME_PATH))
            case "/redirect/loop":
                self._send_redirect(LOOP_PATH)
            case "/slow":
                if not server.pause(settings.slow_seconds):
                    self._send_static(HOME_PATH, server)
            case "/error/503":
                self._send_status_page(HTTPStatus.SERVICE_UNAVAILABLE)
            case "/missing":
                self._send_status_page(HTTPStatus.NOT_FOUND)
            case "/big":
                self._send_big(settings.big_bytes, with_length=True)
            case "/big/unsized":
                self._send_big(settings.big_bytes, with_length=False)
            case "/not-html":
                self._send_body(HTTPStatus.OK, NOT_HTML_BODY, BINARY_TYPE)
            case _:
                self._send_static(path, server)

    def _send_robots(self, server: SampleSiteServer) -> None:
        """Answer ``/robots.txt`` the way the current ``RobotsMode`` asks for."""
        settings = server.settings
        mode = settings.robots_mode
        if mode is RobotsMode.MISSING:
            self._send_status_page(HTTPStatus.NOT_FOUND)
        elif mode is RobotsMode.SERVER_ERROR:
            self._send_status_page(HTTPStatus.SERVICE_UNAVAILABLE)
        elif mode is RobotsMode.FILE or not server.pause(settings.robots_delay_seconds):
            self._send_static(ROBOTS_PATH, server)

    def _send_static(self, path: str, server: SampleSiteServer) -> None:
        """Send a file below the site folder, or 404 when there is none."""
        file = self._resolve(path, server.folder)
        if file is None:
            self._send_status_page(HTTPStatus.NOT_FOUND)
            return
        content_type = CONTENT_TYPES.get(file.suffix.lower(), BINARY_TYPE)
        self._send_body(HTTPStatus.OK, file.read_bytes(), content_type)

    def _resolve(self, path: str, folder: Path) -> Path | None:
        """Turn a request path into a file inside the site folder.

        Args:
            path: Path part of the request target, still percent-encoded.
            folder: Resolved site folder.

        Returns:
            The file to send, or None when the path names no file or would leave the folder.
        """
        relative = unquote(path).lstrip("/\\")
        try:
            candidate = (folder / relative).resolve()
        except (OSError, ValueError):
            return None
        if not candidate.is_relative_to(folder):
            return None
        if candidate.is_dir():
            candidate = candidate / INDEX_FILE
        return candidate if candidate.is_file() else None

    def _send_redirect(self, location: str) -> None:
        """Send a 302 that points to another address."""
        body = f'<a href="{location}">Moved</a>'.encode()
        self.send_response(HTTPStatus.FOUND)
        self.send_header("Location", location)
        self._finish_headers(HTML_TYPE, len(body))
        self.wfile.write(body)

    def _send_big(self, size: int, with_length: bool) -> None:
        """Send an HTML body of exactly ``size`` bytes, in chunks."""
        self.send_response(HTTPStatus.OK)
        self._finish_headers(HTML_TYPE, size if with_length else None)
        for offset in range(0, size, len(BIG_CHUNK)):
            self.wfile.write(BIG_CHUNK[: size - offset])

    def _send_status_page(self, status: HTTPStatus) -> None:
        """Send a tiny HTML page that names an error status."""
        page = STATUS_PAGE.format(code=status.value, phrase=status.phrase)
        self._send_body(status, page.encode("utf-8"), HTML_TYPE)

    def _send_body(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
        """Send a complete answer with a known length."""
        self.send_response(status)
        self._finish_headers(content_type, len(body))
        self.wfile.write(body)

    def _finish_headers(self, content_type: str, length: int | None) -> None:
        """Send the headers every answer shares and end the header block."""
        self.send_header("Content-Type", content_type)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
