from typing import Final

from scrapelab.core.extractors.extractor import Extractor
from scrapelab.core.models import Dataset, DatasetKind, FetchedPage

LINKS_DATASET_NAME: Final[str] = "Links"
LINK_COLUMNS: Final[tuple[str, ...]] = ("text", "url")
LINK_XPATH: Final[str] = "//a[@href]"


class LinkExtractor(Extractor):
    """Lists the text and absolute address of every link on a page.

    Only links that lead to a web page are listed: ``mailto:``, ``javascript:`` and other
    schemes, empty links and bare ``#fragment`` links are left out. Links to other sites
    are listed, because listing them requests nothing.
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
        rows: list[tuple[str, ...]] = []
        for anchor in self._parse(page).xpath(LINK_XPATH):
            url = self._web_address(page.url, anchor.attrib.get("href", ""))
            if url is not None:
                self._add_row(rows, (self._text(anchor), url), LINKS_DATASET_NAME)
        if not rows:
            return ()
        return (self._dataset(page, LINKS_DATASET_NAME, DatasetKind.LINKS, LINK_COLUMNS, rows),)
