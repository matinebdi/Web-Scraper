import codecs
import math
import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

import requests

from scrapelab.core.errors import DataLimitError, FetchError
from scrapelab.core.limits import (
    MAX_REDIRECTS,
    MAX_RESPONSE_BYTES,
    REQUEST_TIMEOUT_SECONDS,
    USER_AGENT,
)
from scrapelab.core.models import FetchedPage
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
    requested, so a redirect can never lead the run to another site. At most
    ``MAX_REDIRECTS`` hops are followed. Only HTML, XHTML and plain text are accepted, and a
    body larger than ``MAX_RESPONSE_BYTES`` is abandoned as soon as that is known. Every
    response is closed before ``fetch`` returns or raises.

    The HTTP session belongs to the caller, so ``open()`` and ``close()`` acquire and
    release nothing; they only mark when ``fetch()`` may be called.

    Attributes:
        timeout_seconds: Longest time one request may take, in seconds, for connecting and
            for each wait on the server.
    """

    def __init__(
        self,
        session: requests.Session,
        policy: UrlPolicy,
        timeout_seconds: float = REQUEST_TIMEOUT_SECONDS,
    ) -> None:
        """Create a page source for one run.

        Args:
            session: HTTP session reused for every request; owned and closed by the caller.
            policy: The run's policy; checks every address and every redirect hop.
            timeout_seconds: Longest time one request may take, in seconds. Must be
                positive and finite.

        Raises:
            ValueError: If ``timeout_seconds`` is not positive and finite.
        """
        if not (math.isfinite(timeout_seconds) and timeout_seconds > 0):
            raise ValueError(f"timeout_seconds must be positive and finite, got {timeout_seconds}")
        self._session: Final[requests.Session] = session
        self._policy: Final[UrlPolicy] = policy
        self._timeout_seconds: Final[float] = timeout_seconds
        self._opened: bool = False
        self._closed: bool = False

    @property
    def timeout_seconds(self) -> float:
        """Longest time one request may take, in seconds."""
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
            FetchError: If the request times out or cannot connect, the status is 400 or
                above or not a usable answer, the content is not HTML, XHTML or plain
                text, or there are more than ``MAX_REDIRECTS`` redirects.
            DataLimitError: If the body is larger than ``MAX_RESPONSE_BYTES``.
        """
        if not self._opened or self._closed:
            raise RuntimeError("fetch() needs an open page source; call open() first")
        if page_number < 1:
            raise ValueError(f"page_number starts at 1, got {page_number}")
        address = self._policy.check(url)
        for _ in range(MAX_REDIRECTS + 1):
            with self._request(address) as response:
                if response.status_code not in REDIRECT_STATUSES:
                    return self._page_of(address, response, page_number)
                address = self._next_hop(address, response)
        raise FetchError(f"{url} redirects more than {MAX_REDIRECTS} times")

    def close(self) -> None:
        """Mark the source as finished; ``fetch()`` is refused from now on."""
        self._closed = True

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

    def _page_of(self, address: str, response: requests.Response, page_number: int) -> FetchedPage:
        """Check a final answer, read its body and build the page.

        Raises:
            FetchError: If the status or the content type is not usable.
            DataLimitError: If the body, or its text, is larger than ``MAX_RESPONSE_BYTES``.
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
        body = self._read_body(address, response)
        html = self._decode(body, content_type)
        if len(html.encode("utf-8", errors="surrogatepass")) > MAX_RESPONSE_BYTES:
            raise DataLimitError(f"the text of {address} is larger than {MAX_RESPONSE_BYTES} bytes")
        return FetchedPage(url=address, status_code=status, html=html, page_number=page_number)

    def _read_body(self, address: str, response: requests.Response) -> bytes:
        """Read the whole body in chunks, abandoning it past ``MAX_RESPONSE_BYTES``.

        Raises:
            DataLimitError: If the declared or the received size is over the limit.
            FetchError: If the connection fails while the body is read.
        """
        declared = response.headers.get("Content-Length", "")
        if declared.isascii() and declared.isdigit() and int(declared) > MAX_RESPONSE_BYTES:
            message = f"{address} declares {declared} bytes; the limit is {MAX_RESPONSE_BYTES}"
            raise DataLimitError(message)
        body = bytearray()
        try:
            # Bounded by MAX_RESPONSE_BYTES: every chunk adds at least one byte.
            for chunk in response.iter_content(chunk_size=READ_CHUNK_BYTES):
                body.extend(chunk)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise DataLimitError(f"{address} is larger than {MAX_RESPONSE_BYTES} bytes")
        except requests.RequestException as error:
            raise FetchError(f"could not read {address}: {error}") from error
        return bytes(body)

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
