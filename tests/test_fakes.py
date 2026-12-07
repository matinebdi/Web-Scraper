from datetime import UTC, datetime
from typing import Final

import pytest
from scrapelab.core.errors import FetchError, UrlNotAllowedError
from scrapelab.core.models import (
    FetchedPage,
    FrameStage,
    LogEntry,
    LogLevel,
    PreviewFrame,
    RobotsVerdict,
)

from tests.support.fake_page_source import FakePageSource
from tests.support.recording_observer import RecordingObserver

FIRST_URL: Final[str] = "http://127.0.0.1:8765/page-1.html"
SECOND_URL: Final[str] = "http://127.0.0.1:8765/page-2.html"
REFUSED_URL: Final[str] = "http://127.0.0.1:8765/redirect"
AT: Final[datetime] = datetime(2026, 1, 5, 9, 30, tzinfo=UTC)


class TestFakePageSource:
    """Checks that the fake serves its mapping and records every call."""

    def test_known_address_returns_its_html(self) -> None:
        """A mapped address comes back as a page with the given number and status 200."""
        source = FakePageSource({FIRST_URL: "<h1>One</h1>"})
        page = source.fetch(FIRST_URL, 3)
        assert page == FetchedPage(FIRST_URL, 200, "<h1>One</h1>", 3)

    def test_mapped_exception_is_raised(self) -> None:
        """An address mapped to an exception raises exactly that exception."""
        refusal = UrlNotAllowedError("redirect left the site")
        source = FakePageSource({REFUSED_URL: refusal})
        with pytest.raises(UrlNotAllowedError) as caught:
            source.fetch(REFUSED_URL, 1)
        assert caught.value is refusal

    def test_unknown_address_raises_fetch_error(self) -> None:
        """An address that is not mapped behaves like a missing page."""
        with pytest.raises(FetchError, match="no page"):
            FakePageSource({}).fetch(SECOND_URL, 1)

    def test_calls_are_recorded_in_order(self) -> None:
        """Open, every fetch and close are kept in the order they happened."""
        source = FakePageSource({FIRST_URL: "", SECOND_URL: ""})
        source.open()
        source.fetch(FIRST_URL, 1)
        source.fetch(SECOND_URL, 2)
        source.close()
        assert source.calls == ("open", f"fetch {FIRST_URL}", f"fetch {SECOND_URL}", "close")
        assert source.fetched_urls == (FIRST_URL, SECOND_URL)

    def test_failed_fetch_is_recorded_too(self) -> None:
        """A fetch that raises still appears in the record."""
        source = FakePageSource({})
        with pytest.raises(FetchError):
            source.fetch(FIRST_URL, 1)
        assert source.fetched_urls == (FIRST_URL,)

    def test_status_code_is_configurable(self) -> None:
        """Every page served carries the configured status."""
        source = FakePageSource({FIRST_URL: ""}, status_code=203)
        assert source.fetch(FIRST_URL, 1).status_code == 203


class TestRecordingObserver:
    """Checks that the observer keeps every report in order."""

    def test_every_report_is_kept(self) -> None:
        """Each kind of report lands in its own collection and in the event order."""
        observer = RecordingObserver()
        entry = LogEntry(AT, LogLevel.WARNING, "slow page")
        verdict = RobotsVerdict(FIRST_URL, True, "http://127.0.0.1:8765/robots.txt", "")
        frame = PreviewFrame(FIRST_URL, 1, FrameStage.LOADING, b"png", 0)
        page = FetchedPage(FIRST_URL, 200, "", 1)
        observer.robots_checked(verdict)
        observer.progress(1, 5)
        observer.frame_captured(frame)
        observer.log(entry)
        observer.page_done(page, ())
        assert observer.events == ("robots", "progress", "frame", "log", "page")
        assert observer.verdicts == (verdict,)
        assert observer.progress_calls == ((1, 5),)
        assert observer.frames == (frame,)
        assert observer.entries == (entry,)
        assert observer.pages == ((page, ()),)

    def test_messages_can_be_filtered_by_level(self) -> None:
        """Log text is available in full and per severity."""
        observer = RecordingObserver()
        observer.log(LogEntry(AT, LogLevel.INFO, "started"))
        observer.log(LogEntry(AT, LogLevel.ERROR, "failed"))
        assert observer.messages == ("started", "failed")
        assert observer.messages_at(LogLevel.ERROR) == ("failed",)

    def test_new_observer_is_empty(self) -> None:
        """Nothing is reported before a run starts."""
        observer = RecordingObserver()
        assert observer.events == ()
        assert observer.pages == ()
