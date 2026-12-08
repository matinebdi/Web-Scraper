import logging
import time
from typing import Final

import pytest
from scrapelab.core.errors import DataLimitError
from scrapelab.core.extractors.link_extractor import LinkExtractor
from scrapelab.core.limits import MAX_LINK_DEPTH, MAX_ROWS_PER_DATASET
from scrapelab.core.models import PAGE_URL_COLUMN, DatasetKind

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()
EXTRACTOR_LOGGER: Final[str] = "scrapelab.core.extractors.link_extractor"
QUICK_SECONDS: Final[float] = 5.0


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

    def test_links_nested_past_the_depth_limit_are_skipped(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Links nested more than ``MAX_LINK_DEPTH`` deep are left out with one warning."""
        html = "".join(f"<a href='/{level}'><div>{level}" for level in range(MAX_LINK_DEPTH + 2))
        with caplog.at_level(logging.WARNING, logger=EXTRACTOR_LOGGER):
            (links,) = LinkExtractor().extract(PAGES.inline(html))
        assert [row[2] for row in links.rows] == [
            PAGES.url(str(level)) for level in range(MAX_LINK_DEPTH)
        ]
        assert links.rows[0][1] == "".join(str(level) for level in range(MAX_LINK_DEPTH + 2))
        assert "skipped 2 links" in caplog.records[0].getMessage()


class TestLinkExtractorWorkIsBounded:
    """Hostile pages finish quickly, with a result or ``DataLimitError``.

    The bound ``QUICK_SECONDS`` is generous on purpose; the times measured on the
    development machine are a small fraction of it.
    """

    @pytest.mark.parametrize(
        "html",
        [
            pytest.param("<a href=/x><div>y" * 150_000, id="150000-nested-links"),
            pytest.param("<a href=mailto:x>" * 150_000, id="150000-mail-links"),
            pytest.param("<span>" * 200_000 + "<a href=/x>y</a>" * 20_000, id="deep-links"),
            pytest.param("<a href=/x>" + "<span>x" * 600_000, id="link-around-600000-elements"),
            pytest.param("<a href='/" + "x" * 4_900_000 + "'>y</a>", id="4900000-character-href"),
        ],
    )
    def test_hostile_page_is_read_quickly(self, html: str) -> None:
        """Nested, numerous, deep, huge and long links are read in time."""
        began = time.perf_counter()
        LinkExtractor().extract(PAGES.inline(html))
        assert time.perf_counter() - began < QUICK_SECONDS
