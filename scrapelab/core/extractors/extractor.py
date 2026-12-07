from abc import ABC, abstractmethod
from typing import Final
from urllib.parse import urljoin, urlsplit

from parsel import Selector

from scrapelab.core.errors import DataLimitError, ExtractionError
from scrapelab.core.limits import MAX_ROWS_PER_DATASET
from scrapelab.core.models import PAGE_URL_COLUMN, Dataset, DatasetKind, FetchedPage

WEB_SCHEMES: Final[frozenset[str]] = frozenset({"http", "https"})
ELEMENT_XPATH: Final[str] = "self::*"
TEXT_XPATH: Final[str] = "string(.)"


class Extractor(ABC):
    """Base class for how one page is turned into datasets.

    Besides the contract, the base class holds the small steps every extractor shares:
    parsing the page, reading text, making links absolute, and building a dataset whose
    first column is ``page_url`` within ``MAX_ROWS_PER_DATASET`` rows.
    """

    @abstractmethod
    def extract(self, page: FetchedPage) -> tuple[Dataset, ...]:
        """Turn one page into datasets.

        Args:
            page: The downloaded page; its ``url`` is used to make links absolute and fills
                the ``page_url`` column.

        Returns:
            Zero or more datasets; none when the page holds nothing of this kind.

        Raises:
            ExtractionError: If the page or a selector cannot be used.
            DataLimitError: If one dataset would hold more than ``MAX_ROWS_PER_DATASET``
                rows, or the page would give more than ``MAX_DATASETS`` datasets.
        """

    def _parse(self, page: FetchedPage) -> Selector:
        """Parse the page's HTML; broken markup is repaired the way lxml repairs it.

        Raises:
            ExtractionError: If the HTML cannot be parsed at all.
        """
        try:
            return Selector(text=page.html, type="html")
        except (ValueError, SyntaxError) as error:
            raise ExtractionError(f"the page {page.url} cannot be parsed: {error}") from error

    def _text(self, node: Selector) -> str:
        """Text of a node with runs of whitespace turned into single spaces.

        For an element this is all the text inside it; for a text or attribute node
        (from ``::text`` or ``::attr()``) it is the node's own value.
        """
        is_element = bool(node.xpath(ELEMENT_XPATH))
        text = node.xpath(TEXT_XPATH).get(default="") if is_element else node.get()
        return " ".join(text.split())

    def _join(self, page_url: str, link: str) -> str:
        """Join a link to the page it was found on; a malformed link is kept as written."""
        trimmed = link.strip()
        try:
            return urljoin(page_url, trimmed)
        except ValueError:
            # A link Python cannot parse is still data; show it as the page wrote it.
            return trimmed

    def _web_address(self, page_url: str, link: str) -> str | None:
        """Absolute http or https address of a link, or None when the link is not one.

        Empty links and bare fragments point back at the page itself, and other schemes
        (``mailto:``, ``javascript:``, ``data:``) are not web pages, so all give None.
        """
        trimmed = link.strip()
        if not trimmed or trimmed.startswith("#"):
            return None
        joined = self._join(page_url, trimmed)
        try:
            parts = urlsplit(joined)
        except ValueError:
            # Kept as written by _join because it is malformed: not a usable address.
            return None
        if parts.scheme.lower() not in WEB_SCHEMES or not parts.netloc:
            return None
        return joined

    def _add_row(self, rows: list[tuple[str, ...]], row: tuple[str, ...], name: str) -> None:
        """Append one row, refusing to grow past ``MAX_ROWS_PER_DATASET``.

        Raises:
            DataLimitError: If ``rows`` already holds ``MAX_ROWS_PER_DATASET`` rows.
        """
        if len(rows) >= MAX_ROWS_PER_DATASET:
            message = f"dataset {name!r} has more than {MAX_ROWS_PER_DATASET} rows on one page"
            raise DataLimitError(message)
        rows.append(row)

    def _dataset(
        self,
        page: FetchedPage,
        name: str,
        kind: DatasetKind,
        columns: tuple[str, ...],
        rows: list[tuple[str, ...]],
    ) -> Dataset:
        """Build a dataset with ``page_url`` put in front of the columns and of every row."""
        prefixed = tuple((page.url, *row) for row in rows)
        return Dataset(name, kind, (PAGE_URL_COLUMN, *columns), prefixed)
