from typing import Any, Final

from scrapelab.core.extractors.extractor import Extractor
from scrapelab.core.models import Dataset, DatasetKind, FetchedPage

IMAGES_DATASET_NAME: Final[str] = "Images"
IMAGE_COLUMNS: Final[tuple[str, ...]] = ("src", "alt")
IMAGE_XPATH: Final[str] = "//img[@src]"


class ImageExtractor(Extractor):
    """Lists the address and description of every image on a page.

    An image is listed when its ``src`` leads to an http or https address; inline
    ``data:`` images and images without ``src`` (often loaded later by JavaScript) are
    left out. A missing ``alt`` is an empty cell.

    The images are read as lxml elements, without building a parsel ``Selector`` for
    each, and let go of deepest first (see ``Extractor._hold``), so a page of a million
    images, or of many images deep inside nested elements, is read in time.
    """

    def extract(self, page: FetchedPage) -> tuple[Dataset, ...]:
        """List the images of one page in document order.

        Args:
            page: The downloaded page; relative ``src`` values are joined to its ``url``.

        Returns:
            One dataset named ``Images`` with columns ``page_url``, ``src`` and ``alt``,
            or no dataset when the page has no image with a web address.

        Raises:
            ExtractionError: If the page cannot be parsed.
            DataLimitError: If the page has more than ``MAX_ROWS_PER_DATASET`` images.
        """
        images: list[Any] = self._parse(page).root.xpath(IMAGE_XPATH)
        held = self._hold(images, page.url)
        rows: list[tuple[str, ...]] = []
        try:
            for image in images:
                src = self._web_address(page.url, image.get("src", ""))
                if src is not None:
                    alt = " ".join(image.get("alt", "").split())
                    self._add_row(rows, (src, alt), IMAGES_DATASET_NAME)
        finally:
            self._release(images, held)
        if not rows:
            return ()
        dataset = self._dataset(page, IMAGES_DATASET_NAME, DatasetKind.IMAGES, IMAGE_COLUMNS, rows)
        return (dataset,)
