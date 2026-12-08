import logging
import time
from typing import Final

import pytest
from scrapelab.core.errors import DataLimitError
from scrapelab.core.extractors.heading_extractor import HeadingExtractor
from scrapelab.core.limits import MAX_HEADING_DEPTH, MAX_ROWS_PER_DATASET
from scrapelab.core.models import PAGE_URL_COLUMN, DatasetKind

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()
EXTRACTOR_LOGGER: Final[str] = "scrapelab.core.extractors.heading_extractor"
QUICK_SECONDS: Final[float] = 5.0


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

    def test_nested_headings_past_the_depth_limit_are_skipped(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Headings nested more than ``MAX_HEADING_DEPTH`` deep are left out with a warning."""
        html = "<h2>a<h3>b" * MAX_HEADING_DEPTH
        with caplog.at_level(logging.WARNING, logger=EXTRACTOR_LOGGER):
            (headings,) = HeadingExtractor().extract(PAGES.inline(html))
        assert [row[1] for row in headings.rows] == ["2", "3"] * (MAX_HEADING_DEPTH // 2)
        assert headings.rows[0][2] == "ab" * MAX_HEADING_DEPTH
        assert "skipped 6 headings" in caplog.records[0].getMessage()

    def test_more_headings_than_rows_are_refused(self) -> None:
        """One heading more than ``MAX_ROWS_PER_DATASET`` is refused before any text is read."""
        html = "<h2>x</h2>" * (MAX_ROWS_PER_DATASET + 1)
        with pytest.raises(DataLimitError, match=str(MAX_ROWS_PER_DATASET)):
            HeadingExtractor().extract(PAGES.inline(html))


class TestHeadingExtractorWorkIsBounded:
    """Hostile pages finish quickly, with a result or ``DataLimitError``."""

    @pytest.mark.parametrize(
        "html",
        [
            pytest.param("<h2>a<h3>b" * 16_000, id="160KB-nested-headings"),
            pytest.param("<h1>" + "<span>x" * 600_000, id="heading-around-600000-elements"),
            pytest.param("<span>" * 200_000 + "<h2>x</h2>" * 20_000, id="deep-headings"),
        ],
    )
    def test_hostile_page_is_read_quickly(self, html: str) -> None:
        """Nested headings, a heading of huge text and deep headings are read in time."""
        began = time.perf_counter()
        HeadingExtractor().extract(PAGES.inline(html))
        assert time.perf_counter() - began < QUICK_SECONDS

    def test_page_of_too_many_headings_is_refused_quickly(self) -> None:
        """A 2.5 MB page of nested headings ends in ``DataLimitError`` in time."""
        began = time.perf_counter()
        with pytest.raises(DataLimitError):
            HeadingExtractor().extract(PAGES.inline("<h2>a<h3>b" * 245_000))
        assert time.perf_counter() - began < QUICK_SECONDS
