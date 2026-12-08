import gzip
import math
from collections.abc import Mapping
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final
from urllib.parse import unquote, urlsplit

from scrapelab.core.policy.robots_gate import MAX_ROBOTS_BYTES
from tests.support.robots_mode import RobotsMode
from tests.support.sample_site_server import SampleSiteServer

INDEX_FILE: Final[str] = "index.html"
ROBOTS_PATH: Final[str] = "/robots.txt"
MOVED_ROBOTS_PATH: Final[str] = "/robots-moved.txt"
HOME_PATH: Final[str] = "/index.html"
STAFF_PATH: Final[str] = "/private/staff.html"
CHAIN_STEP_PATH: Final[str] = "/redirect/chain/step-2"
LOOP_PATH: Final[str] = "/redirect/loop"
ERROR_ROUTES: Final[Mapping[str, HTTPStatus]] = MappingProxyType(
    {
        f"/error/{status.value}": status
        for status in (
            HTTPStatus.UNAUTHORIZED,
            HTTPStatus.FORBIDDEN,
            HTTPStatus.GONE,
            HTTPStatus.TOO_MANY_REQUESTS,
            HTTPStatus.SERVICE_UNAVAILABLE,
        )
    }
)
UNREADABLE_REDIRECTS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "/redirect/latin-1-location": "/priv\u00e9/../index.html",
        "/redirect/broken-ipv6": "http://[::1",
    }
)
UNUSABLE_CHARSETS: Final[frozenset[str]] = frozenset(
    {"idna", "punycode", "utf-7", "unicode_escape", "base64"}
)
DECLARED_CHARSET_PREFIX: Final[str] = "/charset/declared/"
DISGUISED_STAFF_REDIRECTS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "/redirect/encoded-slash": "/private%2Fstaff.html",
        "/redirect/encoded-dot-slash": "/listing/..%2Fprivate%2Fstaff.html",
        "/redirect/encoded-backslash": "/listing/..%5Cprivate%5Cstaff.html",
        "/redirect/backslash": "/listing/..\\private\\staff.html",
    }
)
HTML_TYPE: Final[str] = "text/html; charset=utf-8"
TEXT_TYPE: Final[str] = "text/plain; charset=utf-8"
BINARY_TYPE: Final[str] = "application/octet-stream"
PNG_TYPE: Final[str] = "image/png"
CONTENT_TYPES: Final[Mapping[str, str]] = MappingProxyType(
    {
        ".html": HTML_TYPE,
        ".txt": TEXT_TYPE,
        ".svg": "image/svg+xml",
        ".json": "application/json",
        ".png": PNG_TYPE,
        ".pdf": "application/pdf",
    }
)
PHOTO_PATH: Final[str] = "/files/photo.png"
LEDGER_PATH: Final[str] = "/private/ledger.pdf"
NAMED_FILE_PREFIX: Final[str] = "/files/named/"
FILE_REDIRECTS: Final[Mapping[str, str]] = MappingProxyType(
    {"/redirect/file": PHOTO_PATH, "/redirect/file-private": LEDGER_PATH}
)
BINARY_CHUNK: Final[bytes] = bytes(range(256)) * 256
TRICKLE_FILE_PIECE: Final[bytes] = b"0123456789abcdef"
BIG_CHUNK: Final[bytes] = b"<p>filler line for the big page</p>\n" * 2048
NOT_HTML_BODY: Final[bytes] = bytes(range(64))
STATUS_PAGE: Final[str] = (
    '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{code} {phrase}</title>'
    "</head><body><h1>{code} {phrase}</h1></body></html>"
)
TRICKLE_STEP_SECONDS: Final[float] = 0.05
TRICKLE_PAGE_HEAD: Final[bytes] = (
    b"<!DOCTYPE html><html><head><title>Trickle</title></head><body>"
)
TRICKLE_PAGE_PIECE: Final[bytes] = b"<p>one more piece</p>\n"
TRICKLE_PAGE_TAIL: Final[bytes] = b"<h1>Trickle</h1></body></html>"
TRICKLE_ROBOTS_PIECE: Final[bytes] = b"# still coming\n"
CHARSET_TEXT: Final[str] = "Café £5 €9"
CHARSET_PAGE: Final[str] = (
    "<html><head>{meta}<title>Charset</title></head><body><p>{text}</p></body></html>"
)
WINDOWS_1252_META: Final[str] = '<meta charset="windows-1252">'
LATIN_1_TEXT: Final[str] = "Café £5"
OVERSIZED_ROBOTS_HEAD: Final[bytes] = b"User-agent: *\nDisallow: /private/\n"
OVERSIZED_ROBOTS_STRADDLING: Final[bytes] = b"Disallow: /index.html\n"
OVERSIZED_ROBOTS_INSIDE_BYTES: Final[int] = len(b"Disallow: /ind")
OVERSIZED_ROBOTS_PAST: Final[bytes] = b"Disallow: /listing/\n"
FILLER_LINE: Final[bytes] = b"#" * 99 + b"\n"


class SampleSiteHandler(BaseHTTPRequestHandler):
    """Answers one GET request to the sample site.

    Every request is first recorded in the site's hits. Dynamic routes:

    - ``/robots.txt``: the data file, 404, 503, 429, a slow, trickling, redirected or
      oversized answer, as ``RobotsMode`` says.
    - ``/redirect/inside``: 302 to ``/index.html``.
    - ``/redirect/chain``: 302 to ``/redirect/chain/step-2``, which 302s to ``/index.html``.
    - ``/redirect/outside``: 302 to ``http://localhost:<port>/index.html``.
    - ``/redirect/loop``: 302 to itself.
    - ``/redirect/private``: 302 to ``/private/staff.html``, which robots.txt disallows.
    - ``/redirect/dot-private``: 302 to ``/listing/%2e%2e/private/staff.html``, the
      staff page behind a percent-encoded ``..``.
    - ``/redirect/encoded-slash``, ``/redirect/encoded-dot-slash``,
      ``/redirect/encoded-backslash`` and ``/redirect/backslash``: 302 to the staff page
      spelled with an encoded slash, an encoded slash after ``..``, an encoded backslash
      after ``..``, or plain backslashes after ``..`` (``DISGUISED_STAFF_REDIRECTS``).
      This site, like many lenient servers, serves the staff page for each of them.
    - ``/redirect/latin-1-location``: 302 whose Location holds a byte that is not
      UTF-8; ``/redirect/broken-ipv6``: 302 to ``http://[::1`` (``UNREADABLE_REDIRECTS``).
    - ``/redirect/other-port``: 302 to ``/index.html`` on the same host, one port higher.
    - ``/redirect/https``: 302 to ``https://127.0.0.1:<port>/index.html``.
    - ``/slow``: ``index.html`` after the configured wait.
    - ``/trickle``: an HTML page whose headers come at once and whose body comes in
      small pieces every ``TRICKLE_STEP_SECONDS`` over the configured trickle time.
    - ``/charset/header``: a page in ISO-8859-1, declared in the Content-Type header.
    - ``/charset/meta``: a page in windows-1252, declared only by ``<meta charset>``.
    - ``/charset/bom``: a UTF-8 page with a byte order mark whose header wrongly says
      ISO-8859-1.
    - ``/charset/declared/<name>``: a UTF-8 page whose header declares the character
      set ``<name>``, one of ``UNUSABLE_CHARSETS`` (codecs that are not web encodings).
    - ``/error/401``, ``/error/403``, ``/error/410``, ``/error/429`` and ``/error/503``:
      that status (``ERROR_ROUTES``). ``/missing``: 404.
    - ``/big``: an HTML body of the configured size with a Content-Length header.
    - ``/big/unsized``: the same body without Content-Length; the connection close ends it.
    - ``/not-html``: a small ``application/octet-stream`` body.

    Files to download (the static ones are ``/files/photo.png``, a small real PNG,
    ``/files/report.pdf``, a PDF-like binary, and ``/private/ledger.pdf``, a file in the
    folder robots.txt disallows):

    - ``/files/named/<anything>``: the bytes of ``/files/photo.png`` as ``image/png``,
      whatever the last part of the path says, for file names with unsafe characters,
      without an extension, or the same as another file's.
    - ``/files/big.bin``: a binary body of the configured big size with Content-Length;
      ``/files/big-unsized.bin``: the same without it.
    - ``/files/packed.bin``: that many zero bytes, sent gzip-compressed, so the
      Content-Length is small and only the decoded size is over a limit.
    - ``/files/trickle.bin``: a binary body that trickles like ``/trickle``.
    - ``/redirect/file``: 302 to ``/files/photo.png``; ``/redirect/file-outside``: 302 to
      it on host ``localhost``; ``/redirect/file-private``: 302 to ``/private/ledger.pdf``
      (``FILE_REDIRECTS``).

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
            case "/redirect/loop":
                self._send_redirect(LOOP_PATH)
            case "/slow":
                if not server.pause(settings.slow_seconds):
                    self._send_static(HOME_PATH, server)
            case "/trickle":
                self._send_trickle(server, TRICKLE_PAGE_HEAD, TRICKLE_PAGE_PIECE, TRICKLE_PAGE_TAIL)
            case _ if path in ERROR_ROUTES:
                self._send_status_page(ERROR_ROUTES[path])
            case "/missing":
                self._send_status_page(HTTPStatus.NOT_FOUND)
            case "/big":
                self._send_big(settings.big_bytes, with_length=True)
            case "/big/unsized":
                self._send_big(settings.big_bytes, with_length=False)
            case "/not-html":
                self._send_body(HTTPStatus.OK, NOT_HTML_BODY, BINARY_TYPE)
            case _ if path.startswith("/files/"):
                self._send_file_route(path, server)
            case _ if path.startswith("/redirect/"):
                self._send_named_redirect(path, server)
            case _ if path.startswith("/charset/"):
                self._send_charset_page(path, server)
            case _:
                self._send_static(path, server)

    def _send_named_redirect(self, path: str, server: SampleSiteServer) -> None:
        """Answer the redirects off the site, to another port or scheme, or into ``/private/``.

        Any other ``/redirect/`` path is looked up as a file, so it gets 404.
        """
        port = server.port
        match path:
            case "/redirect/outside":
                self._send_redirect(server.other_host_url(HOME_PATH))
            case "/redirect/file-outside":
                self._send_redirect(server.other_host_url(PHOTO_PATH))
            case _ if path in FILE_REDIRECTS:
                self._send_redirect(FILE_REDIRECTS[path])
            case "/redirect/private":
                self._send_redirect(STAFF_PATH)
            case "/redirect/dot-private":
                self._send_redirect("/listing/%2e%2e/private/staff.html")
            case _ if path in DISGUISED_STAFF_REDIRECTS:
                self._send_redirect(DISGUISED_STAFF_REDIRECTS[path])
            case _ if path in UNREADABLE_REDIRECTS:
                self._send_redirect(UNREADABLE_REDIRECTS[path])
            case "/redirect/other-port":
                self._send_redirect(server.url(HOME_PATH).replace(f":{port}/", f":{port + 1}/"))
            case "/redirect/https":
                self._send_redirect(server.url(HOME_PATH).replace("http://", "https://"))
            case _:
                self._send_static(path, server)

    def _send_file_route(self, path: str, server: SampleSiteServer) -> None:
        """Answer the dynamic files to download; any other ``/files/`` path is a static file."""
        settings = server.settings
        match path:
            case _ if path.startswith(NAMED_FILE_PREFIX):
                photo = (server.folder / PHOTO_PATH.lstrip("/")).read_bytes()
                self._send_body(HTTPStatus.OK, photo, PNG_TYPE)
            case "/files/big.bin":
                self._send_binary(settings.big_bytes, with_length=True)
            case "/files/big-unsized.bin":
                self._send_binary(settings.big_bytes, with_length=False)
            case "/files/packed.bin":
                self._send_packed(settings.big_bytes)
            case "/files/trickle.bin":
                self._send_trickle(server, b"", TRICKLE_FILE_PIECE, b"", BINARY_TYPE)
            case _:
                self._send_static(path, server)

    def _send_binary(self, size: int, with_length: bool) -> None:
        """Send a binary body of exactly ``size`` bytes, in chunks."""
        self.send_response(HTTPStatus.OK)
        self._finish_headers(BINARY_TYPE, size if with_length else None)
        for offset in range(0, size, len(BINARY_CHUNK)):
            self.wfile.write(BINARY_CHUNK[: size - offset])

    def _send_packed(self, size: int) -> None:
        """Send ``size`` zero bytes gzip-compressed, with the compressed length declared."""
        body = gzip.compress(bytes(size))
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Encoding", "gzip")
        self._finish_headers(BINARY_TYPE, len(body))
        self.wfile.write(body)

    def _send_charset_page(self, path: str, server: SampleSiteServer) -> None:
        """Answer the pages that test how a body's character set is found."""
        match path:
            case "/charset/header":
                body = CHARSET_PAGE.format(meta="", text=LATIN_1_TEXT).encode("iso-8859-1")
                self._send_body(HTTPStatus.OK, body, "text/html; charset=iso-8859-1")
            case "/charset/meta":
                page = CHARSET_PAGE.format(meta=WINDOWS_1252_META, text=CHARSET_TEXT)
                self._send_body(HTTPStatus.OK, page.encode("windows-1252"), "text/html")
            case _ if path.removeprefix(DECLARED_CHARSET_PREFIX) in UNUSABLE_CHARSETS:
                name = path.removeprefix(DECLARED_CHARSET_PREFIX)
                body = CHARSET_PAGE.format(meta="", text=CHARSET_TEXT).encode("utf-8")
                self._send_body(HTTPStatus.OK, body, f"text/html; charset={name}")
            case "/charset/bom":
                page = CHARSET_PAGE.format(meta="", text=CHARSET_TEXT)
                body = b"\xef\xbb\xbf" + page.encode("utf-8")
                self._send_body(HTTPStatus.OK, body, "text/html; charset=iso-8859-1")
            case _:
                self._send_static(path, server)

    def _send_robots(self, server: SampleSiteServer) -> None:
        """Answer ``/robots.txt`` the way the current ``RobotsMode`` asks for."""
        settings = server.settings
        mode = settings.robots_mode
        match mode:
            case RobotsMode.MISSING:
                self._send_status_page(HTTPStatus.NOT_FOUND)
            case RobotsMode.SERVER_ERROR:
                self._send_status_page(HTTPStatus.SERVICE_UNAVAILABLE)
            case RobotsMode.TOO_MANY_REQUESTS:
                self._send_status_page(HTTPStatus.TOO_MANY_REQUESTS)
            case RobotsMode.REDIRECT:
                self._send_redirect(MOVED_ROBOTS_PATH)
            case RobotsMode.REDIRECT_OUTSIDE:
                self._send_redirect(server.other_host_url(ROBOTS_PATH))
            case RobotsMode.OVERSIZED:
                self._send_body(HTTPStatus.OK, self._oversized_robots(), TEXT_TYPE)
            case RobotsMode.TRICKLE:
                tail = (server.folder / "robots.txt").read_bytes()
                self._send_trickle(server, b"", TRICKLE_ROBOTS_PIECE, tail, TEXT_TYPE)
            case RobotsMode.SLOW:
                if not server.pause(settings.robots_delay_seconds):
                    self._send_static(ROBOTS_PATH, server)
            case _:
                self._send_static(ROBOTS_PATH, server)

    def _oversized_robots(self) -> bytes:
        """Build a robots.txt longer than ``MAX_ROBOTS_BYTES``, as ``RobotsMode.OVERSIZED`` says.

        The straddling line starts exactly ``OVERSIZED_ROBOTS_INSIDE_BYTES`` before the
        limit, so the part within it reads ``Disallow: /ind``.
        """
        inside = MAX_ROBOTS_BYTES - OVERSIZED_ROBOTS_INSIDE_BYTES
        filler_bytes = inside - len(OVERSIZED_ROBOTS_HEAD)
        full_lines, remainder = divmod(filler_bytes, len(FILLER_LINE))
        last_line = b"#" * (remainder - 1) + b"\n" if remainder else b""
        return b"".join(
            (
                OVERSIZED_ROBOTS_HEAD,
                FILLER_LINE * full_lines,
                last_line,
                OVERSIZED_ROBOTS_STRADDLING,
                OVERSIZED_ROBOTS_PAST,
            )
        )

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

    def _send_trickle(
        self,
        server: SampleSiteServer,
        head: bytes,
        piece: bytes,
        tail: bytes,
        content_type: str = HTML_TYPE,
    ) -> None:
        """Send the headers at once, then ``head``, one ``piece`` per step, and ``tail``.

        The pieces fill the configured trickle time, one every ``TRICKLE_STEP_SECONDS``.
        Sending stops early when the site is stopping; a client that hangs up ends it too.
        """
        steps = max(1, math.ceil(server.settings.trickle_seconds / TRICKLE_STEP_SECONDS))
        self.send_response(HTTPStatus.OK)
        self._finish_headers(content_type, len(head) + steps * len(piece) + len(tail))
        self.wfile.write(head)
        for _ in range(steps):
            if server.pause(TRICKLE_STEP_SECONDS):
                return
            self.wfile.write(piece)
            self.wfile.flush()
        self.wfile.write(tail)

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
