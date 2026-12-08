import logging
from typing import Any, Final

from scrapelab.core.extractors.extractor import Extractor
from scrapelab.core.limits import MAX_LINK_DEPTH
from scrapelab.core.models import Dataset, DatasetKind, FetchedPage

LINKS_DATASET_NAME: Final[str] = "Links"
LINK_COLUMNS: Final[tuple[str, ...]] = ("text", "url")
LINK_XPATH: Final[str] = "//a[@href]"
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class LinkExtractor(Extractor):
    """Lists the text and absolute address of every link on a page.

    Only links that lead to a web page are listed: ``mailto:``, ``javascript:`` and other
    schemes, empty links and bare ``#fragment`` links are left out. Links to other sites
    are listed, because listing them requests nothing. The text of a link is all the text
    inside it, that of links nested in it included.

    The work is bounded, so a small hostile page cannot keep the extractor busy. The links
    are read as lxml elements, without building a parsel ``Selector`` for each. A link
    nested more than ``MAX_LINK_DEPTH`` links deep is not listed, since every link around
    it reads its text again: a warning naming how many were skipped goes to Python's
    ``logging`` (logger ``scrapelab.core.extractors.link_extractor``).
    """

    def extract(self, page: FetchedPage) -> tuple[Dataset, ...]:
        """List the links of one page in document order.

        Args:
            page: The downloaded page; relative links are joined to its ``url``.

        Returns:
            One dataset named ``Links`` with columns ``page_url``, ``text`` and ``url``,
            or no dataset when the page has no web link.

        Raises:
            ExtractionError: If the page cannot be parsed.
            DataLimitError: If the page has more than ``MAX_ROWS_PER_DATASET`` web links.
        """
        anchors: list[Any] = self._parse(page).root.xpath(LINK_XPATH)
        held = self._hold(anchors, page.url)
        rows: list[tuple[str, ...]] = []
        try:
            skipped = self._read(anchors, held, rows, page.url)
        finally:
            self._release(anchors, held)
        if skipped:
            message = "skipped %d links on %s nested more than %d links deep"
            LOGGER.warning(message, skipped, page.url, MAX_LINK_DEPTH)
        if not rows:
            return ()
        return (self._dataset(page, LINKS_DATASET_NAME, DatasetKind.LINKS, LINK_COLUMNS, rows),)

    def _read(
        self, anchors: list[Any], held: dict[Any, int], rows: list[tuple[str, ...]], page_url: str
    ) -> int:
        """Add the text and address of every web link to ``rows``.

        Returns:
            How many links, web or not, were left out for being nested more than
            ``MAX_LINK_DEPTH`` links deep.

        Raises:
            DataLimitError: If ``rows`` would grow past ``MAX_ROWS_PER_DATASET`` rows.
        """
        skipped = 0
        for anchor in anchors:
            if self._held_depth(anchor, held) > MAX_LINK_DEPTH:
                skipped += 1
                continue
            url = self._web_address(page_url, anchor.get("href", ""))
            if url is not None:
                self._add_row(rows, (self._element_text(anchor), url), LINKS_DATASET_NAME)
        return skipped
