import logging
from typing import Any, Final

from scrapelab.core.errors import DataLimitError
from scrapelab.core.extractors.extractor import Extractor
from scrapelab.core.limits import MAX_HEADING_DEPTH, MAX_ROWS_PER_DATASET
from scrapelab.core.models import Dataset, DatasetKind, FetchedPage

HEADINGS_DATASET_NAME: Final[str] = "Headings"
HEADING_COLUMNS: Final[tuple[str, ...]] = ("level", "text")
# One step instead of the union //h1 | //h2 | ...: lxml joins the parts of a union in time
# that grows with their sizes multiplied, which is slow on a page of nested headings. One
# name test per element is also about twice as fast as six ``self::`` tests.
HEADING_XPATH: Final[str] = (
    "//*[contains(' h1 h2 h3 h4 h5 h6 ', concat(' ', local-name(), ' '))]"
)
# One heading more than a dataset may hold is enough to know the page has too many.
HEADINGS_TO_READ_XPATH: Final[str] = (
    f"({HEADING_XPATH})[position() <= {MAX_ROWS_PER_DATASET + 1}]"
)
HEADING_TAGS: Final[frozenset[str]] = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class HeadingExtractor(Extractor):
    """Lists the headings of a page, h1 to h6, in document order.

    The level is the heading's number as text (``"1"`` for ``h1``). Headings without
    text, such as one holding only an image, are listed with an empty text. The text of
    a heading is all the text inside it, that of headings nested in it included.

    The work is bounded, so a small hostile page cannot keep the extractor busy. A page
    with more than ``MAX_ROWS_PER_DATASET`` headings, nested ones included, is refused
    with ``DataLimitError`` before any text is read. A heading nested more than
    ``MAX_HEADING_DEPTH`` headings deep (one in no other heading is 1 deep) is not
    listed, since every heading around it reads its text again: a warning naming how many
    were skipped goes to Python's
    ``logging`` (logger ``scrapelab.core.extractors.heading_extractor``), and its text
    still counts in the headings around it.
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
        headings: list[Any] = self._parse(page).root.xpath(HEADINGS_TO_READ_XPATH)
        found = len(headings)
        held = self._hold(headings, page.url)
        try:
            if found > MAX_ROWS_PER_DATASET:
                message = f"{page.url} has more than {MAX_ROWS_PER_DATASET} headings"
                raise DataLimitError(f"{message}, nested ones included")
            rows = self._rows(headings, held)
        finally:
            self._release(headings, held)
        skipped = found - len(rows)
        if skipped:
            message = "skipped %d headings on %s nested more than %d headings deep"
            LOGGER.warning(message, skipped, page.url, MAX_HEADING_DEPTH)
        if not rows:
            return ()
        name, kind = HEADINGS_DATASET_NAME, DatasetKind.HEADINGS
        return (self._dataset(page, name, kind, HEADING_COLUMNS, rows),)

    def _rows(self, headings: list[Any], held: dict[Any, int]) -> list[tuple[str, ...]]:
        """The level and text of every heading nested at most ``MAX_HEADING_DEPTH`` deep.

        Raises:
            DataLimitError: If there are more than ``MAX_ROWS_PER_DATASET`` such headings.
        """
        rows: list[tuple[str, ...]] = []
        for heading in headings:
            if self._held_depth(heading, held) <= MAX_HEADING_DEPTH:
                tag = str(heading.tag).lower()
                assert tag in HEADING_TAGS, f"heading query matched a <{tag}> element"
                row = (tag[1:], self._element_text(heading))
                self._add_row(rows, row, HEADINGS_DATASET_NAME)
        return rows
