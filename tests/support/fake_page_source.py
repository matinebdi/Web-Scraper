from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from scrapelab.core.errors import FetchError
from scrapelab.core.models import FetchedPage
from scrapelab.core.sources.page_source import PageSource

MAX_RECORDED_CALLS: Final[int] = 10_000
OPEN_CALL: Final[str] = "open"
CLOSE_CALL: Final[str] = "close"
FETCH_CALL_PREFIX: Final[str] = "fetch "


class FakePageSource(PageSource):
    """Serves pages from memory and records how it was used.

    Each address maps either to the HTML to return or to an exception to raise. An address
    that is not in the mapping raises ``FetchError``, like a page that does not exist.
    Every call is recorded in order as ``"open"``, ``"fetch <url>"`` or ``"close"``.

    Attributes:
        calls: Every call so far, oldest first.
        fetched_urls: The address of every ``fetch()`` call, oldest first.
        status_code: HTTP status given to every page served.
    """

    def __init__(self, pages: Mapping[str, str | Exception], status_code: int = 200) -> None:
        """Create a page source.

        Args:
            pages: Address to the HTML of that page, or to the exception ``fetch()`` raises
                for it.
            status_code: HTTP status given to every page served.
        """
        self._pages: Final[Mapping[str, str | Exception]] = MappingProxyType(dict(pages))
        self._calls: Final[list[str]] = []
        self.status_code: Final[int] = status_code

    @property
    def calls(self) -> tuple[str, ...]:
        """Every call so far, oldest first."""
        return tuple(self._calls)

    @property
    def fetched_urls(self) -> tuple[str, ...]:
        """The address of every ``fetch()`` call, oldest first."""
        prefix_length = len(FETCH_CALL_PREFIX)
        return tuple(
            call[prefix_length:] for call in self._calls if call.startswith(FETCH_CALL_PREFIX)
        )

    def open(self) -> None:
        """Record that the source was opened."""
        self._record(OPEN_CALL)

    def fetch(self, url: str, page_number: int) -> FetchedPage:
        """Serve one page from memory.

        Args:
            url: Address of the page; it must be a key of the mapping.
            page_number: Position of the page in the run, starting at 1.

        Returns:
            The page, with the address unchanged and the configured status.

        Raises:
            FetchError: If the address is not in the mapping.
            Exception: The exception the mapping gives for this address.
        """
        self._record(FETCH_CALL_PREFIX + url)
        content = self._pages.get(url)
        if content is None:
            raise FetchError(f"no page at {url}")
        if isinstance(content, Exception):
            raise content
        return FetchedPage(url, self.status_code, content, page_number)

    def close(self) -> None:
        """Record that the source was closed."""
        self._record(CLOSE_CALL)

    def _record(self, call: str) -> None:
        """Append one call, refusing to grow past ``MAX_RECORDED_CALLS``.

        Raises:
            OverflowError: If more than ``MAX_RECORDED_CALLS`` calls were made.
        """
        if len(self._calls) >= MAX_RECORDED_CALLS:
            raise OverflowError(f"more than {MAX_RECORDED_CALLS} calls recorded")
        self._calls.append(call)
