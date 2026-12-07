import csv
import logging
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Final
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup, Tag

START_URL: Final[str] = "https://quotes.toscrape.com/"
ALLOWED_HOSTS: Final[frozenset[str]] = frozenset({"quotes.toscrape.com"})
MAX_PAGES: Final[int] = 50
REQUEST_TIMEOUT_SECONDS: Final[float] = 10.0
OUTPUT_PATH: Final[Path] = Path("quotes.csv")
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class ScraperError(Exception):
    """Base class for every error this scraper raises on purpose."""


class FetchError(ScraperError):
    """Raised when a page cannot be downloaded."""


class ParseError(ScraperError):
    """Raised when a page does not have the expected structure."""


class PageLimitError(ScraperError):
    """Raised when the listing is longer than the declared page limit."""


@dataclass(frozen=True, slots=True)
class Quote:
    """One quotation scraped from the site.

    Attributes:
        text: The quotation as shown on the page.
        author: Name of the person the quotation is attributed to.
    """

    text: str
    author: str

    def __post_init__(self) -> None:
        """Reject records that would corrupt the exported data."""
        if not self.text.strip():
            raise ValueError("text must not be empty")
        if not self.author.strip():
            raise ValueError("author must not be empty")


@dataclass(frozen=True, slots=True)
class QuotePage:
    """The useful content of one listing page.

    Attributes:
        quotes: Quotes in the order they appear on the page.
        next_url: Absolute URL of the following page, or None on the last page.
    """

    quotes: tuple[Quote, ...]
    next_url: str | None


class PageSource(ABC):
    """Base class for anything that can turn a URL into HTML."""

    @abstractmethod
    def fetch(self, url: str) -> str:
        """Download one page.

        Args:
            url: Absolute URL of the page.

        Returns:
            The decoded HTML of the page.

        Raises:
            FetchError: If the page cannot be downloaded.
        """


class QuoteSink(ABC):
    """Base class for anything that can store scraped quotes."""

    @abstractmethod
    def write(self, quotes: tuple[Quote, ...]) -> None:
        """Store the quotes.

        Args:
            quotes: Quotes to store, in the order they were scraped.
        """


class HttpPageSource(PageSource):
    """Downloads pages over HTTP from the allow-listed hosts.

    Attributes:
        timeout_seconds: Longest time one request may take.
    """

    def __init__(
        self, session: requests.Session, timeout_seconds: float = REQUEST_TIMEOUT_SECONDS
    ) -> None:
        """Create a page source.

        Args:
            session: HTTP session reused for every request.
            timeout_seconds: Longest time one request may take.

        Raises:
            ValueError: If ``timeout_seconds`` is not positive.
        """
        if timeout_seconds <= 0:
            raise ValueError(f"timeout_seconds must be positive, got {timeout_seconds}")
        self._session: Final[requests.Session] = session
        self.timeout_seconds: Final[float] = timeout_seconds

    def fetch(self, url: str) -> str:
        """Download one page.

        Args:
            url: Absolute URL on an allow-listed host.

        Returns:
            The decoded HTML of the page.

        Raises:
            ValueError: If the URL points outside the allow-listed hosts.
            FetchError: If the request fails or the server answers with an error status.
        """
        host = urlsplit(url).hostname
        if host not in ALLOWED_HOSTS:
            raise ValueError(f"host is not allow-listed: {host!r}")
        try:
            response = self._session.get(url, timeout=self.timeout_seconds)
            response.raise_for_status()
        except requests.RequestException as error:
            raise FetchError(f"could not download {url}") from error
        return response.text


class QuoteParser:
    """Turns the HTML of a listing page into quotes."""

    def parse(self, html: str, page_url: str) -> QuotePage:
        """Extract every quote and the link to the next page.

        Args:
            html: HTML of one listing page.
            page_url: URL the HTML came from, used to resolve relative links.

        Returns:
            The quotes on the page and where the listing continues.

        Raises:
            ParseError: If a quote block lacks its text or its author.
        """
        soup = BeautifulSoup(html, "lxml")
        quotes = tuple(self._parse_quote(block) for block in soup.select("div.quote"))
        link = soup.select_one("li.next > a")
        next_url = None if link is None else urljoin(page_url, str(link["href"]))
        return QuotePage(quotes, next_url)

    def _parse_quote(self, block: Tag) -> Quote:
        """Build one quote from its HTML block."""
        text = block.select_one("span.text")
        author = block.select_one("small.author")
        if text is None or author is None:
            raise ParseError("quote block is missing its text or its author")
        return Quote(text.get_text(strip=True), author.get_text(strip=True))


class CsvQuoteSink(QuoteSink):
    """Writes quotes to a CSV file with a header row.

    Attributes:
        path: File the quotes are written to.
    """

    def __init__(self, path: Path) -> None:
        """Create a sink.

        Args:
            path: File to create or overwrite.

        Raises:
            ValueError: If the path does not end in ``.csv``.
        """
        if path.suffix != ".csv":
            raise ValueError(f"expected a .csv path, got {path}")
        self.path: Final[Path] = path

    def write(self, quotes: tuple[Quote, ...]) -> None:
        """Store the quotes.

        Args:
            quotes: Quotes to store, in the order they were scraped.
        """
        with self.path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(("text", "author"))
            writer.writerows((quote.text, quote.author) for quote in quotes)


class QuoteScraper:
    """Walks the paginated listing and hands every quote to a sink."""

    def __init__(
        self, source: PageSource, parser: QuoteParser, sink: QuoteSink, max_pages: int = MAX_PAGES
    ) -> None:
        """Create a scraper from its collaborators.

        Args:
            source: Where pages are downloaded from.
            parser: Turns each downloaded page into quotes.
            sink: Where the collected quotes are stored.
            max_pages: Upper bound on how many listing pages are followed.

        Raises:
            ValueError: If ``max_pages`` is not positive.
        """
        if max_pages < 1:
            raise ValueError(f"max_pages must be positive, got {max_pages}")
        self._source: Final[PageSource] = source
        self._parser: Final[QuoteParser] = parser
        self._sink: Final[QuoteSink] = sink
        self._max_pages: Final[int] = max_pages

    def run(self, start_url: str) -> int:
        """Scrape the whole listing and store the result.

        Args:
            start_url: URL of the first listing page.

        Returns:
            Number of quotes stored.

        Raises:
            PageLimitError: If the listing continues past the declared page limit.
        """
        quotes: list[Quote] = []
        url = start_url
        for _ in range(self._max_pages):
            page = self._parser.parse(self._source.fetch(url), url)
            quotes.extend(page.quotes)
            if page.next_url is None:
                self._sink.write(tuple(quotes))
                return len(quotes)
            url = page.next_url
        raise PageLimitError(f"listing continues past {self._max_pages} pages")


def main() -> int:
    """Build the scraper from its parts and run it.

    Returns:
        Process exit status: 0 on success, 1 when scraping failed.
    """
    logging.basicConfig(level=logging.INFO)
    with requests.Session() as session:
        scraper = QuoteScraper(HttpPageSource(session), QuoteParser(), CsvQuoteSink(OUTPUT_PATH))
        try:
            count = scraper.run(START_URL)
        except ScraperError:
            LOGGER.exception("scraping failed")
            return 1
    LOGGER.info("stored %d quotes in %s", count, OUTPUT_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
