import codecs
import math
import re
import time
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

import requests
from urllib3.exceptions import HTTPError as TransportError

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.errors import (
    DataLimitError,
    FetchError,
    RobotsDisallowedError,
    RunCancelledError,
)
from scrapelab.core.limits import (
    MAX_REDIRECTS,
    MAX_RESPONSE_BYTES,
    REQUEST_TIMEOUT_SECONDS,
    USER_AGENT,
)
from scrapelab.core.models import FetchedPage
from scrapelab.core.policy.robots_gate import RobotsGate
from scrapelab.core.policy.url_policy import UrlPolicy
from scrapelab.core.sources.page_source import PageSource

REQUEST_HEADERS: Final[Mapping[str, str]] = MappingProxyType({"User-Agent": USER_AGENT})
REDIRECT_STATUSES: Final[frozenset[int]] = frozenset({301, 302, 303, 307, 308})
SUCCESS_STATUSES: Final[range] = range(200, 300)
FIRST_ERROR_STATUS: Final[int] = 400
ACCEPTED_CONTENT_TYPES: Final[frozenset[str]] = frozenset(
    {"text/html", "application/xhtml+xml", "text/plain"}
)
READ_CHUNK_BYTES: Final[int] = 65_536
CHARSET_SNIFF_BYTES: Final[int] = 1_024
DEFAULT_ENCODING: Final[str] = "utf-8"
UTF8_BOM: Final[bytes] = codecs.BOM_UTF8
CHARSET_PARAMETER: Final[re.Pattern[str]] = re.compile(
    r";\s*charset\s*=\s*[\"']?([\w.:-]+)", re.IGNORECASE
)
META_CHARSET: Final[re.Pattern[bytes]] = re.compile(
    rb"<meta[^>]{0,200}?charset\s*=\s*[\"']?\s*([\w.:-]+)", re.IGNORECASE
)


class HttpPageSource(PageSource):
    """Downloads pages with ``requests``, following redirects one hop at a time.

    Every address, and every redirect hop, passes the run's ``UrlPolicy`` before it is
    requested, so a redirect can never lead the run to another site, scheme or port. Every
    redirect hop is also put to the run's ``RobotsGate`` before it is requested, so a
    redirect cannot lead into a path robots.txt forbids; the first address is not, because
    the crawl asks about it before calling ``fetch``. At most ``MAX_REDIRECTS`` hops are
    followed. Only HTML, XHTML and plain text are accepted, and a body larger than
    ``MAX_RESPONSE_BYTES`` is abandoned as soon as that is known. Every response is closed
    before ``fetch`` returns or raises.

    Each hop has ``timeout_seconds`` in all, from sending the request to the last byte of
    the body: the connection and every wait on the server are bounded by it, and the body
    is read in small steps against a monotonic clock. The run's ``CancelFlag`` is looked
    at before every hop and between those steps, so Stop ends a slow download at the next
    piece that arrives; a server that sends nothing at all is waited for until the
    timeout.

    The HTTP session belongs to the caller, so ``open()`` and ``close()`` acquire and
    release nothing; they only mark when ``fetch()`` may be called.

    Attributes:
        timeout_seconds: Longest time one request may take in all, in seconds, from
            sending it to the last byte of its answer; each redirect hop gets its own.
    """

    def __init__(
        self,
        session: requests.Session,
        policy: UrlPolicy,
        robots: RobotsGate,
        cancel: CancelFlag,
        timeout_seconds: float = REQUEST_TIMEOUT_SECONDS,
    ) -> None:
        """Create a page source for one run.

        Args:
            session: HTTP session reused for every request; owned and closed by the caller.
            policy: The run's policy; checks every address and every redirect hop.
            robots: The run's robots gate; checks every redirect hop before it is requested.
            cancel: The run's stop request; looked at before every hop and while reading.
            timeout_seconds: Longest time one request may take in all, in seconds. Must be
                positive and finite.

        Raises:
            ValueError: If ``timeout_seconds`` is not positive and finite.
        """
        if not (math.isfinite(timeout_seconds) and timeout_seconds > 0):
            raise ValueError(f"timeout_seconds must be positive and finite, got {timeout_seconds}")
        self._session: Final[requests.Session] = session
        self._policy: Final[UrlPolicy] = policy
        self._robots: Final[RobotsGate] = robots
        self._cancel: Final[CancelFlag] = cancel
        self._timeout_seconds: Final[float] = timeout_seconds
        self._opened: bool = False
        self._closed: bool = False

    @property
    def timeout_seconds(self) -> float:
        """Longest time one request may take in all, in seconds."""
        return self._timeout_seconds

    def open(self) -> None:
        """Get ready to fetch; called once before the first page.

        Raises:
            RuntimeError: If the source was opened before.
        """
        if self._opened:
            raise RuntimeError("this page source was already opened")
        self._opened = True

    def fetch(self, url: str, page_number: int) -> FetchedPage:
        """Download one page, following redirects one checked hop at a time.

        Args:
            url: Absolute address of the page; checked again by the policy here.
            page_number: Position of the page in the run, starting at 1.

        Returns:
            The page with its final address after redirects, normalised by the policy, its
            status and its decoded text.

        Raises:
            RuntimeError: If the source is not open.
            ValueError: If ``page_number`` is below 1.
            UrlNotAllowedError: If the address or a redirect hop is refused by the policy;
                the refused address is never requested.
            RobotsDisallowedError: If robots.txt does not allow a redirect hop; that
                address is never requested.
            RobotsUnavailableError: If robots.txt was not read yet and cannot be read now
                when a redirect hop is checked.
            RunCancelledError: If the run's flag is raised before a hop or while the
                body is read.
            FetchError: If the request fails or cannot connect, the answer takes longer
                than ``timeout_seconds`` in all, the status is 400 or above or not a
                usable answer, the content is not HTML, XHTML or plain text, or there are
                more than ``MAX_REDIRECTS`` redirects.
            DataLimitError: If the body is larger than ``MAX_RESPONSE_BYTES``.
        """
        if not self._opened or self._closed:
            raise RuntimeError("fetch() needs an open page source; call open() first")
        if page_number < 1:
            raise ValueError(f"page_number starts at 1, got {page_number}")
        address = self._policy.check(url)
        for hop in range(MAX_REDIRECTS + 1):
            self._stop_if_cancelled(address)
            if hop > 0:
                self._check_robots(address)
            deadline = time.monotonic() + self._timeout_seconds
            with self._request(address) as response:
                if response.status_code not in REDIRECT_STATUSES:
                    return self._page_of(address, response, page_number, deadline)
                address = self._next_hop(address, response)
        raise FetchError(f"{url} redirects more than {MAX_REDIRECTS} times")

    def close(self) -> None:
        """Mark the source as finished; ``fetch()`` is refused from now on."""
        self._closed = True

    def _stop_if_cancelled(self, address: str) -> None:
        """Raise when the user stopped the run.

        Raises:
            RunCancelledError: If the run's flag is raised.
        """
        if self._cancel.is_cancelled:
            raise RunCancelledError(f"the run was stopped while {address} was being downloaded")

    def _check_robots(self, address: str) -> None:
        """Ask robots.txt about a redirect hop before it is requested.

        Raises:
            RobotsDisallowedError: If robots.txt does not allow the address.
            RobotsUnavailableError: If robots.txt cannot be read.
            UrlNotAllowedError: If the policy refuses the address.
        """
        verdict = self._robots.check(address)
        if not verdict.allowed:
            raise RobotsDisallowedError(verdict)

    def _request(self, address: str) -> requests.Response:
        """Send one GET without following redirects, leaving the body unread.

        Raises:
            FetchError: If the request times out or cannot connect.
        """
        try:
            return self._session.get(
                address,
                headers=REQUEST_HEADERS,
                timeout=self._timeout_seconds,
                allow_redirects=False,
                stream=True,
            )
        except requests.RequestException as error:
            raise FetchError(f"could not request {address}: {error}") from error

    def _next_hop(self, address: str, response: requests.Response) -> str:
        """Return the address a redirect points to, once the policy accepts it.

        Raises:
            FetchError: If the redirect has no Location header.
            UrlNotAllowedError: If the policy refuses the target.
        """
        location = response.headers.get("Location")
        if not location:
            raise FetchError(f"{address} redirects without a Location header")
        return self._policy.resolve(address, location)

    def _page_of(
        self, address: str, response: requests.Response, page_number: int, deadline: float
    ) -> FetchedPage:
        """Check a final answer, read its body before ``deadline`` and build the page.

        Raises:
            FetchError: If the status or the content type is not usable, or the body takes
                too long.
            DataLimitError: If the body, or its text, is larger than ``MAX_RESPONSE_BYTES``.
            RunCancelledError: If the run is stopped while the body is read.
        """
        status = response.status_code
        if status >= FIRST_ERROR_STATUS:
            raise FetchError(f"{address} answered with HTTP status {status} {response.reason}")
        if status not in SUCCESS_STATUSES:
            raise FetchError(f"{address} answered with unexpected HTTP status {status}")
        content_type = response.headers.get("Content-Type", "")
        media_type = content_type.split(";", 1)[0].strip().lower()
        if media_type not in ACCEPTED_CONTENT_TYPES:
            shown = media_type or "none"
            raise FetchError(f"{address} is not a page: its Content-Type is {shown}")
        body = self._read_body(address, response, deadline)
        html = self._decode(body, content_type)
        if len(html.encode("utf-8", errors="surrogatepass")) > MAX_RESPONSE_BYTES:
            raise DataLimitError(f"the text of {address} is larger than {MAX_RESPONSE_BYTES} bytes")
        return FetchedPage(url=address, status_code=status, html=html, page_number=page_number)

    def _read_body(self, address: str, response: requests.Response, deadline: float) -> bytes:
        """Read the whole body in small steps, abandoning it past ``MAX_RESPONSE_BYTES``.

        Each step reads what has arrived, at most ``READ_CHUNK_BYTES``, so the clock and
        the stop request are looked at between steps however slowly the server sends.

        Raises:
            DataLimitError: If the declared or the received size is over the limit.
            FetchError: If the connection fails while the body is read, or the monotonic
                clock passes ``deadline`` first.
            RunCancelledError: If the run's flag is raised while the body is read.
        """
        self._check_declared_size(address, response)
        body = bytearray()
        try:
            # Every step but the last adds at least one byte, so this bound is never reached.
            for _ in range(MAX_RESPONSE_BYTES + 2):
                self._stop_if_cancelled(address)
                if time.monotonic() > deadline:
                    message = f"{address} took longer than {self._timeout_seconds} s in all"
                    raise FetchError(message)
                chunk = response.raw.read1(READ_CHUNK_BYTES, decode_content=True)
                if not chunk:
                    break
                body.extend(chunk)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise DataLimitError(f"{address} is larger than {MAX_RESPONSE_BYTES} bytes")
        except (TransportError, requests.RequestException, OSError) as error:
            raise FetchError(f"could not read {address}: {error}") from error
        return bytes(body)

    def _check_declared_size(self, address: str, response: requests.Response) -> None:
        """Refuse a body whose Content-Length is already over ``MAX_RESPONSE_BYTES``.

        Raises:
            DataLimitError: If the declared size is over the limit.
        """
        declared = response.headers.get("Content-Length", "")
        if declared.isascii() and declared.isdigit() and int(declared) > MAX_RESPONSE_BYTES:
            message = f"{address} declares {declared} bytes; the limit is {MAX_RESPONSE_BYTES}"
            raise DataLimitError(message)

    def _decode(self, body: bytes, content_type: str) -> str:
        """Decode a body with the best-known character set, replacing undecodable bytes.

        A UTF-8 byte order mark wins, then the ``charset`` of the Content-Type header,
        then a ``<meta charset>`` in the first ``CHARSET_SNIFF_BYTES`` bytes, then UTF-8.
        An unknown or non-text encoding name falls back to UTF-8.
        """
        if body.startswith(UTF8_BOM):
            return body[len(UTF8_BOM) :].decode(DEFAULT_ENCODING, errors="replace")
        encoding = self._declared_encoding(body, content_type)
        try:
            return body.decode(encoding, errors="replace")
        except LookupError:
            return body.decode(DEFAULT_ENCODING, errors="replace")

    def _declared_encoding(self, body: bytes, content_type: str) -> str:
        """Return the character set the header or the page declares, or UTF-8."""
        header = CHARSET_PARAMETER.search(content_type)
        if header is not None:
            return header.group(1)
        meta = META_CHARSET.search(body[:CHARSET_SNIFF_BYTES])
        if meta is not None:
            return meta.group(1).decode("ascii", errors="replace")
        return DEFAULT_ENCODING
