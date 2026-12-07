from typing import Final

from scrapelab.core.extractors.extractor import Extractor
from scrapelab.core.models import Dataset, DatasetKind, FetchedPage

HEADINGS_DATASET_NAME: Final[str] = "Headings"
HEADING_COLUMNS: Final[tuple[str, ...]] = ("level", "text")
HEADING_XPATH: Final[str] = "//h1 | //h2 | //h3 | //h4 | //h5 | //h6"
TAG_NAME_XPATH: Final[str] = "local-name()"
HEADING_TAGS: Final[frozenset[str]] = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})


class HeadingExtractor(Extractor):
    """Lists the headings of a page, h1 to h6, in document order.

    The level is the heading's number as text (``"1"`` for ``h1``). Headings without
    text, such as one holding only an image, are listed with an empty text.
    """

    def extract(self, page: FetchedPage) -> tuple[Dataset, ...]:
        """List the headings of one page.

        Args:
            page: The downloaded page.

        Returns:
            One dataset named ``Headings`` with columns ``page_url``, ``level`` and
            ``text``, or no dataset when the page has no heading.

        Raises:
            ExtractionError: If the page cannot be parsed.
            DataLimitError: If the page has more than ``MAX_ROWS_PER_DATASET`` headings.
        """
        rows: list[tuple[str, ...]] = []
        for heading in self._parse(page).xpath(HEADING_XPATH):
            tag = heading.xpath(TAG_NAME_XPATH).get(default="").lower()
            assert tag in HEADING_TAGS, f"heading query matched a <{tag}> element"
            self._add_row(rows, (tag[1:], self._text(heading)), HEADINGS_DATASET_NAME)
        if not rows:
            return ()
        name, kind = HEADINGS_DATASET_NAME, DatasetKind.HEADINGS
        return (self._dataset(page, name, kind, HEADING_COLUMNS, rows),)
