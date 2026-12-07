import io
from datetime import datetime
from typing import Final

import pytest

from scrapelab.core.crawl.console_observer import ConsoleObserver
from scrapelab.core.models import (
    PAGE_URL_COLUMN,
    Dataset,
    DatasetKind,
    FetchedPage,
    FrameStage,
    LogEntry,
    LogLevel,
    PreviewFrame,
    RobotsVerdict,
)

PAGE_URL: Final[str] = "https://example.com/catalogue/page-1.html"
ROBOTS_URL: Final[str] = "https://example.com/robots.txt"
PAGE_HTML: Final[str] = "<html><body><h1>Catalogue</h1></body></html>"
FAKE_PNG: Final[bytes] = b"\x89PNG\r\n\x1a\nfake"
LOG_TIME: Final[datetime] = datetime(2026, 3, 4, 9, 5, 7).astimezone()


class TestConsoleObserver:
    """Behaviour of ConsoleObserver: one readable line per report."""

    def test_log_line_carries_time_level_and_message(self) -> None:
        """A log entry is printed with its local time and severity."""
        stream = io.StringIO()
        ConsoleObserver(stream).log(LogEntry(LOG_TIME, LogLevel.WARNING, "Page 4 is missing."))
        assert stream.getvalue() == "09:05:07 WARNING Page 4 is missing.\n"

    def test_progress_line_names_the_page_and_the_limit(self) -> None:
        """Progress is one line with the page number and the page limit."""
        stream = io.StringIO()
        ConsoleObserver(stream).progress(2, 5)
        assert stream.getvalue() == "Page 2 of at most 5\n"

    def test_allowed_verdict_says_so_without_a_rule(self) -> None:
        """An address no rule covers is reported as allowed, with where robots.txt was read."""
        stream = io.StringIO()
        ConsoleObserver(stream).robots_checked(RobotsVerdict(PAGE_URL, True, ROBOTS_URL, ""))
        line = stream.getvalue()
        assert line.startswith(f"robots.txt allows {PAGE_URL}")
        assert "no rule matches" in line
        assert ROBOTS_URL in line
        assert line.count("\n") == 1

    def test_blocked_verdict_shows_its_rule_on_one_line(self) -> None:
        """A refusal is printed with both lines of its rule joined into one."""
        stream = io.StringIO()
        rule = "User-agent: *\nDisallow: /catalogue/"
        ConsoleObserver(stream).robots_checked(RobotsVerdict(PAGE_URL, False, ROBOTS_URL, rule))
        line = stream.getvalue()
        assert line.startswith(f"robots.txt BLOCKS {PAGE_URL}")
        assert "User-agent: *; Disallow: /catalogue/" in line
        assert line.count("\n") == 1

    def test_frames_are_counted_not_printed(self) -> None:
        """Preview pictures print nothing themselves; their count joins the page's line."""
        stream = io.StringIO()
        observer = ConsoleObserver(stream)
        for _ in range(3):
            observer.frame_captured(PreviewFrame(PAGE_URL, 1, FrameStage.LOADING, FAKE_PNG, 0))
        assert stream.getvalue() == ""
        observer.page_done(FetchedPage(PAGE_URL, 200, PAGE_HTML, 1), ())
        assert "3 preview pictures" in stream.getvalue()

    def test_page_line_gives_address_size_and_findings(self) -> None:
        """A scraped page is one line with its address, size in characters, datasets and rows."""
        stream = io.StringIO()
        observer = ConsoleObserver(stream)
        links = Dataset(
            "Links",
            DatasetKind.LINKS,
            (PAGE_URL_COLUMN, "text", "url"),
            ((PAGE_URL, "Next", PAGE_URL), (PAGE_URL, "Home", PAGE_URL)),
        )
        observer.page_done(FetchedPage(PAGE_URL, 200, PAGE_HTML, 1), (links,))
        line = stream.getvalue()
        assert line == (
            f"Page 1 scraped: {PAGE_URL} (HTTP 200, {len(PAGE_HTML)} characters, "
            "1 dataset, 2 rows)\n"
        )

    def test_frame_count_starts_again_for_each_page(self) -> None:
        """Pictures of one page are not counted again on the next page's line."""
        stream = io.StringIO()
        observer = ConsoleObserver(stream)
        observer.frame_captured(PreviewFrame(PAGE_URL, 1, FrameStage.MATCHED, FAKE_PNG, 2))
        observer.page_done(FetchedPage(PAGE_URL, 200, PAGE_HTML, 1), ())
        observer.page_done(FetchedPage(PAGE_URL, 200, PAGE_HTML, 2), ())
        first, second = stream.getvalue().splitlines()
        assert "1 preview picture)" in first
        assert "preview" not in second

    def test_standard_output_is_the_default(self, capsys: pytest.CaptureFixture[str]) -> None:
        """Without a stream, lines go to standard output."""
        ConsoleObserver().progress(1, 1)
        assert capsys.readouterr().out == "Page 1 of at most 1\n"
