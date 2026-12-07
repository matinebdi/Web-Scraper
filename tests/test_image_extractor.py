from typing import Final

from scrapelab.core.extractors.image_extractor import ImageExtractor
from scrapelab.core.models import PAGE_URL_COLUMN, DatasetKind

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()


class TestImageExtractor:
    """Behaviour of ImageExtractor on the home page and on edge cases."""

    def test_home_page_images_are_absolute(self) -> None:
        """Every image is listed with an absolute ``src``; a missing ``alt`` is empty."""
        page = PAGES.page("index.html")
        (images,) = ImageExtractor().extract(page)
        assert images.name == "Images"
        assert images.kind is DatasetKind.IMAGES
        assert images.columns == (PAGE_URL_COLUMN, "src", "alt")
        assert images.rows == (
            (page.url, PAGES.url("images/logo.svg"), "Sample Shop logo"),
            (page.url, PAGES.url("images/lamp.svg"), "Brass desk lamp"),
            (page.url, PAGES.url("images/banner.svg"), ""),
        )

    def test_listing_images_resolve_against_the_page_folder(self) -> None:
        """``../images/item.svg`` on a listing page points to the site's image folder."""
        (images,) = ImageExtractor().extract(PAGES.page("listing/page-1.html"))
        assert {row[1] for row in images.rows} == {PAGES.url("images/item.svg")}
        assert images.rows[0][2] == "Oak side table"

    def test_inline_and_missing_sources_are_skipped(self) -> None:
        """``data:`` images, images without ``src`` and blank ``src`` are left out."""
        html = "<img src='data:image/png;base64,AAAA'><img data-src='lazy.png'><img src=' '>"
        assert ImageExtractor().extract(PAGES.inline(html)) == ()

    def test_page_without_images_gives_nothing(self) -> None:
        """The empty page gives an empty tuple."""
        assert ImageExtractor().extract(PAGES.page("empty.html")) == ()
