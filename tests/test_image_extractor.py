import time
from typing import Final

import pytest
from scrapelab.core.errors import DataLimitError
from scrapelab.core.extractors.image_extractor import ImageExtractor
from scrapelab.core.models import PAGE_URL_COLUMN, DatasetKind

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()
QUICK_SECONDS: Final[float] = 5.0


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


class TestImageExtractorWorkIsBounded:
    """Hostile pages finish quickly, with a result or ``DataLimitError``."""

    @pytest.mark.parametrize(
        "html",
        [
            pytest.param("<img src=data:x>" * 150_000, id="150000-inline-images"),
            pytest.param("<span>" * 200_000 + "<img src=/x>" * 20_000, id="deep-images"),
            pytest.param(
                "<img src='/" + "x" * 2_400_000 + "' alt='" + "y " * 1_200_000 + "'>",
                id="4800000-character-attributes",
            ),
        ],
    )
    def test_hostile_page_is_read_quickly(self, html: str) -> None:
        """Numerous, deep and huge images are read in time."""
        began = time.perf_counter()
        ImageExtractor().extract(PAGES.inline(html))
        assert time.perf_counter() - began < QUICK_SECONDS

    def test_too_many_images_are_refused_quickly(self) -> None:
        """A 2.4 MB page of 200 000 images ends in ``DataLimitError`` in time."""
        began = time.perf_counter()
        with pytest.raises(DataLimitError):
            ImageExtractor().extract(PAGES.inline("<img src=/x>" * 200_000))
        assert time.perf_counter() - began < QUICK_SECONDS
