from typing import Final

import pytest
from scrapelab.core.errors import DataLimitError
from scrapelab.core.extractors.link_extractor import LinkExtractor
from scrapelab.core.limits import MAX_ROWS_PER_DATASET
from scrapelab.core.models import PAGE_URL_COLUMN, DatasetKind

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()


class TestLinkExtractor:
    """Behaviour of LinkExtractor on the home page and on edge cases."""

    def test_home_page_links_are_absolute(self) -> None:
        """Relative and root-relative links are joined; other sites are listed too."""
        page = PAGES.page("index.html")
        (links,) = LinkExtractor().extract(page)
        assert links.name == "Links"
        assert links.kind is DatasetKind.LINKS
        assert links.columns == (PAGE_URL_COLUMN, "text", "url")
        assert {row[0] for row in links.rows} == {page.url}
        assert [row[1:] for row in links.rows] == [
            ("Browse the catalogue", PAGES.url("listing/page-1.html")),
            ("Shipping tables", PAGES.url("tables.html")),
            ("Live offers", PAGES.url("js/index.html")),
            ("Open notice", PAGES.url("private/open.html")),
            ("Staff only", PAGES.url("private/staff.html")),
            ("Empty page", PAGES.url("empty.html")),
            ("our partner site", "https://example.com/"),
        ]

    def test_links_that_are_not_web_pages_are_skipped(self) -> None:
        """``mailto:``, ``javascript:``, ``data:``, empty and fragment links are left out."""
        html = (
            "<a href='mailto:a@b.c'>m</a><a href='javascript:void(0)'>j</a>"
            "<a href='data:text/html,x'>d</a><a href=''>e</a><a href='#top'>f</a>"
            "<a>no href</a><a href='http://[::1'>broken</a><a href=' //cdn.example.org/x '>c</a>"
        )
        (links,) = LinkExtractor().extract(PAGES.inline(html))
        assert [row[1:] for row in links.rows] == [("c", "http://cdn.example.org/x")]

    def test_link_text_whitespace_is_normalised(self) -> None:
        """Text spread over lines and nested elements becomes one line."""
        html = "<a href='a.html'>\n  Read <b>the</b>\n  manual </a>"
        (links,) = LinkExtractor().extract(PAGES.inline(html))
        assert links.rows[0][1] == "Read the manual"

    def test_page_without_links_gives_nothing(self) -> None:
        """The empty page gives an empty tuple."""
        assert LinkExtractor().extract(PAGES.page("empty.html")) == ()

    def test_too_many_links_raise_data_limit_error(self) -> None:
        """More than ``MAX_ROWS_PER_DATASET`` links on one page is refused."""
        html = "<a href='/x'>x</a>" * (MAX_ROWS_PER_DATASET + 1)
        with pytest.raises(DataLimitError, match="Links"):
            LinkExtractor().extract(PAGES.inline(html))
