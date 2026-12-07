import codecs
import math
import re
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
    ScraperError,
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
from scrapelab.core.sources.guarded_adapter import GuardedAdapter
from scrapelab.core.sources.page_source import PageSource
from scrapelab.core.sources.request_failure_wording import RequestFailureWording
from scrapelab.core.sources.request_guard import RequestGuard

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
WEB_ENCODINGS: Final[frozenset[str]] = frozenset(
    {
        "utf-8",
        "utf-8-sig",
        "utf-16",
        "utf-16-le",
        "utf-16-be",
        "ascii",
        "cp866",
        "iso8859-1",
        "iso8859-2",
        "iso8859-3",
        "iso8859-4",
        "iso8859-5",
        "iso8859-6",
        "iso8859-7",
        "iso8859-8",
        "iso8859-9",
        "iso8859-10",
        "iso8859-13",
        "iso8859-14",
        "iso8859-15",
        "iso8859-16",
        "koi8-r",
        "koi8-u",
        "mac-roman",
        "mac-cyrillic",
        "cp874",
        "cp1250",
        "cp1251",
        "cp1252",
        "cp1253",
        "cp1254",
        "cp1255",
        "cp1256",
        "cp1257",
        "cp1258",
        "gbk",
        "gb2312",
        "gb18030",
        "big5",
        "big5hkscs",
        "euc_jp",
        "iso2022_jp",
        "shift_jis",
        "euc_kr",
    }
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
    the body, and is ended at once when the user presses Stop: a ``RequestGuard`` watches
    every hop and cuts its connection when the time is up or the run's ``CancelFlag`` is
    raised, also while the server is still trickling its headers or sends nothing at
    all. The flag is also looked at before every hop and between the small steps the
    body is read in. When a request fails while the flag is raised, the failure is
    reported as ``RunCancelledError``, not as a download error. Other failures are
    worded in plain words by ``RequestFailureWording``.

    A body is decoded with the character set the answer declares when it is one of the
    ``WEB_ENCODINGS``, and as UTF-8 otherwise.

    The HTTP session belongs to the caller; a ``GuardedAdapter`` is mounted on it for
    http and https unless one is there, so the guard can cut its requests. ``open()``
    and ``close()`` acquire and release nothing; they only mark when ``fetch()`` may be
    called.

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
                A ``GuardedAdapter`` is mounted on it for http and https unless one is.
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
        GuardedAdapter.install(session)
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
            RunCancelledError: If the run's flag is raised before a hop, while the request
                is under way or while the body is read.
            FetchError: If the request fails or cannot connect, the answer takes longer
                than ``timeout_seconds`` in all, the status is 400 or above or not a
                usable answer, a redirect address cannot be read, the content is not
                HTML, XHTML or plain text, or there are more than ``MAX_REDIRECTS``
                redirects.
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
            guard = RequestGuard(self._cancel, self._timeout_seconds)
            with guard, self._request(address, guard) as response:
                if response.status_code not in REDIRECT_STATUSES:
                    return self._page_of(address, response, page_number, guard)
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

    def _request(self, address: str, guard: RequestGuard) -> requests.Response:
        """Send one GET without following redirects, leaving the body unread.

        Raises:
            FetchError: If the request fails, times out, cannot connect, or its answer,
                a redirect address included, cannot be read.
            RunCancelledError: If the run's flag is raised while the request is under way.
        """
        try:
            return self._session.get(
                address,
                headers=REQUEST_HEADERS,
                timeout=self._timeout_seconds,
                allow_redirects=False,
                stream=True,
            )
        except (requests.RequestException, TransportError, OSError, ValueError) as error:
            raise self._failure(address, guard, error) from error

    def _failure(self, address: str, guard: RequestGuard, error: Exception) -> ScraperError:
        """Turn an error of a request or a read into the project error that explains it.

        Returns:
            ``RunCancelledError`` when the run's flag is raised, ``FetchError`` saying the
            time ran out when the guard cut the request or its time is up, and otherwise
            ``FetchError`` with the failure in plain words.
        """
        interrupted = self._interruption(address, guard)
        if interrupted is not None:
            return interrupted
        return FetchError(RequestFailureWording.describe(address, error))

    def _interruption(self, address: str, guard: RequestGuard) -> ScraperError | None:
        """The error for a request the user stopped or whose time is up, or None."""
        if self._cancel.is_cancelled:
            return RunCancelledError(f"the run was stopped while {address} was being downloaded")
        if guard.tripped or guard.expired:
            return FetchError(f"{address} took longer than {self._timeout_seconds} s in all")
        return None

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
        self, address: str, response: requests.Response, page_number: int, guard: RequestGuard
    ) -> FetchedPage:
        """Check a final answer, read its body within the guard's time and build the page.

        Raises:
            FetchError: If the status or the content type is not usable, or the body takes
                too long.
            DataLimitError: If the body, or its text, is larger than ``MAX_RESPONSE_BYTES``.
            RunCancelledError: If the run is stopped while the body is read.
        """
        status = response.status_code
        if status >= FIRST_ERROR_STATUS:
            reason = response.reason or ""
            raise FetchError(RequestFailureWording.describe_status(address, status, reason))
        if status not in SUCCESS_STATUSES:
            raise FetchError(f"{address} answered with unexpected HTTP status {status}")
        content_type = response.headers.get("Content-Type", "")
        media_type = content_type.split(";", 1)[0].strip().lower()
        if media_type not in ACCEPTED_CONTENT_TYPES:
            shown = media_type or "none"
            raise FetchError(f"{address} is not a page: its Content-Type is {shown}")
        body = self._read_body(address, response, guard)
        html = self._decode(body, content_type)
        if len(html.encode("utf-8", errors="surrogatepass")) > MAX_RESPONSE_BYTES:
            raise DataLimitError(f"the text of {address} is larger than {MAX_RESPONSE_BYTES} bytes")
        return FetchedPage(url=address, status_code=status, html=html, page_number=page_number)

    def _read_body(self, address: str, response: requests.Response, guard: RequestGuard) -> bytes:
        """Read the whole body in small steps, abandoning it past ``MAX_RESPONSE_BYTES``.

        Each step reads what has arrived, at most ``READ_CHUNK_BYTES``, so the clock and
        the stop request are looked at between steps; a step that waits too long is cut
        by the guard. A body the guard cut short is never kept.

        Raises:
            DataLimitError: If the declared or the received size is over the limit.
            FetchError: If the connection fails while the body is read, or the guard's
                time runs out first.
            RunCancelledError: If the run's flag is raised while the body is read.
        """
        self._check_declared_size(address, response)
        body = bytearray()
        try:
            # Every step but the last adds at least one byte, so this bound is never reached.
            for _ in range(MAX_RESPONSE_BYTES + 2):
                self._stop_if_interrupted(address, guard)
                chunk = response.raw.read1(READ_CHUNK_BYTES, decode_content=True)
                if not chunk:
                    break
                body.extend(chunk)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise DataLimitError(f"{address} is larger than {MAX_RESPONSE_BYTES} bytes")
        except (TransportError, requests.RequestException, OSError, ValueError) as error:
            raise self._failure(address, guard, error) from error
        self._stop_if_interrupted(address, guard)
        return bytes(body)

    def _stop_if_interrupted(self, address: str, guard: RequestGuard) -> None:
        """Raise when the user stopped the run or the request's time is up.

        Raises:
            RunCancelledError: If the run's flag is raised.
            FetchError: If the guard cut the request or its time is up.
        """
        interrupted = self._interruption(address, guard)
        if interrupted is not None:
            raise interrupted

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
        A name that is unknown or not one of the ``WEB_ENCODINGS`` falls back to UTF-8,
        and so does a decoding that fails in spite of replacing bad bytes.
        """
        if body.startswith(UTF8_BOM):
            return body[len(UTF8_BOM) :].decode(DEFAULT_ENCODING, errors="replace")
        encoding = self._web_encoding(self._declared_encoding(body, content_type))
        try:
            return body.decode(encoding, errors="replace")
        except UnicodeError:
            return body.decode(DEFAULT_ENCODING, errors="replace")

    def _web_encoding(self, name: str) -> str:
        """Return the codec a declared character set names, if it is a web encoding, or UTF-8."""
        try:
            codec = codecs.lookup(name).name
        except LookupError:
            return DEFAULT_ENCODING
        return codec if codec in WEB_ENCODINGS else DEFAULT_ENCODING

    def _declared_encoding(self, body: bytes, content_type: str) -> str:
        """Return the character set the header or the page declares, or UTF-8."""
        header = CHARSET_PARAMETER.search(content_type)
        if header is not None:
            return header.group(1)
        meta = META_CHARSET.search(body[:CHARSET_SNIFF_BYTES])
        if meta is not None:
            return meta.group(1).decode("ascii", errors="replace")
        return DEFAULT_ENCODING
