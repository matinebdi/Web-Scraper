from typing import Final

from parsel import Selector

from scrapelab.core.extractors.extractor import Extractor
from scrapelab.core.models import Dataset, DatasetKind, FetchedPage

METADATA_DATASET_NAME: Final[str] = "Metadata"
METADATA_COLUMNS: Final[tuple[str, ...]] = ("name", "value")
TITLE_NAME: Final[str] = "title"
CANONICAL_NAME: Final[str] = "canonical"
LANGUAGE_NAME: Final[str] = "lang"
TITLE_XPATH: Final[str] = "(//title)[1]"
CANONICAL_XPATH: Final[str] = (
    "(//link[@href and contains(concat(' ', normalize-space(@rel), ' '), ' canonical ')])[1]"
)
LANGUAGE_XPATH: Final[str] = "(/html/@lang)[1]"
META_XPATH: Final[str] = "//meta[@content and (@name or @property)]"


class MetadataExtractor(Extractor):
    """Lists the title, description and other ``meta`` values of a page.

    The rows come in this order: ``title`` (the ``<title>`` text), ``canonical`` (the
    canonical link, made absolute), ``lang`` (the ``lang`` of ``<html>``), then every
    ``<meta>`` that has a ``content`` and a non-blank ``name`` or ``property``, named by
    its ``name`` (or its ``property`` when ``name`` is blank) in document order. The first
    three are left out when the page does not have them; meta values are kept as written,
    with whitespace runs turned into single spaces.
    """

    def extract(self, page: FetchedPage) -> tuple[Dataset, ...]:
        """List the metadata of one page.

        Args:
            page: The downloaded page; the canonical link is joined to its ``url``.

        Returns:
            One dataset named ``Metadata`` with columns ``page_url``, ``name`` and
            ``value``, or no dataset when the page has no metadata.

        Raises:
            ExtractionError: If the page cannot be parsed.
            DataLimitError: If the page has more than ``MAX_ROWS_PER_DATASET`` values.
        """
        document = self._parse(page)
        rows: list[tuple[str, ...]] = []
        for row in self._page_values(document, page.url):
            self._add_row(rows, row, METADATA_DATASET_NAME)
        for meta in document.xpath(META_XPATH):
            name = (meta.attrib.get("name", "").strip() or meta.attrib.get("property", "")).strip()
            if name:
                value = " ".join(meta.attrib.get("content", "").split())
                self._add_row(rows, (name, value), METADATA_DATASET_NAME)
        if not rows:
            return ()
        name, kind = METADATA_DATASET_NAME, DatasetKind.METADATA
        return (self._dataset(page, name, kind, METADATA_COLUMNS, rows),)

    def _page_values(self, document: Selector, page_url: str) -> tuple[tuple[str, str], ...]:
        """The title, canonical address and language rows the page has, in that order."""
        values: list[tuple[str, str]] = []
        title = document.xpath(TITLE_XPATH)
        if title and self._text(title[0]):
            values.append((TITLE_NAME, self._text(title[0])))
        canonical = document.xpath(CANONICAL_XPATH)
        if canonical and canonical[0].attrib.get("href", "").strip():
            values.append((CANONICAL_NAME, self._join(page_url, canonical[0].attrib["href"])))
        language = document.xpath(LANGUAGE_XPATH).get(default="").strip()
        if language:
            values.append((LANGUAGE_NAME, language))
        return tuple(values)
