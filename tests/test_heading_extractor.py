from typing import Final

from scrapelab.core.extractors.heading_extractor import HeadingExtractor
from scrapelab.core.models import PAGE_URL_COLUMN, DatasetKind

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()


class TestHeadingExtractor:
    """Behaviour of HeadingExtractor on the home page and on edge cases."""

    def test_home_page_headings_in_document_order(self) -> None:
        """Headings of different levels come in the order they appear."""
        page = PAGES.page("index.html")
        (headings,) = HeadingExtractor().extract(page)
        assert headings.name == "Headings"
        assert headings.kind is DatasetKind.HEADINGS
        assert headings.columns == (PAGE_URL_COLUMN, "level", "text")
        assert [row[1:] for row in headings.rows] == [
            ("1", "Sample Shop"),
            ("2", "Featured"),
            ("3", "Lamps"),
            ("2", "About"),
            ("3", "Contact"),
        ]

    def test_every_level_and_nested_markup(self) -> None:
        """h4 to h6 are found, and text inside nested elements is joined on one line."""
        html = "<h6>six</h6><H4>four\n  <em>and   more</em></H4><h5></h5><h7>not one</h7>"
        (headings,) = HeadingExtractor().extract(PAGES.inline(html))
        assert [row[1:] for row in headings.rows] == [
            ("6", "six"),
            ("4", "four and more"),
            ("5", ""),
        ]

    def test_page_without_headings_gives_nothing(self) -> None:
        """The empty page gives an empty tuple."""
        assert HeadingExtractor().extract(PAGES.page("empty.html")) == ()
