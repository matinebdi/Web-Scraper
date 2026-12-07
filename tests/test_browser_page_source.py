import socket
from collections.abc import Iterator
from typing import Final

import pytest
from parsel import Selector

from scrapelab.core.errors import BrowserError, FetchError, UrlNotAllowedError
from scrapelab.core.limits import MAX_LOADING_FRAMES
from scrapelab.core.models import FetchedPage, FrameStage
from scrapelab.core.policy.url_policy import UrlPolicy
from scrapelab.core.sources.browser_page_source import BrowserPageSource
from scrapelab.core.sources.chrome_driver_factory import ChromeDriverFactory
from scrapelab.core.sources.frame_recorder import OUTLINE_STYLE, FrameRecorder
from tests.support.fake_driver_factory import FakeDriverFactory
from tests.support.fake_web_driver import PNG_SIGNATURE, FakeWebDriver
from tests.support.recording_observer import RecordingObserver
from tests.support.sample_site import SampleSite

START_URL: Final[str] = "http://127.0.0.1:8765/index.html"
CARD_SELECTOR: Final[str] = "article.card"
QUICK_INTERVAL_SECONDS: Final[float] = 0.001
STAGE_ORDER: Final[list[FrameStage]] = [
    FrameStage.LOADING,
    FrameStage.SCROLLING,
    FrameStage.MATCHED,
]


@pytest.fixture(scope="module")
def scraped(
    sample_site_session: SampleSite,
) -> Iterator[tuple[FetchedPage, FetchedPage, RecordingObserver]]:
    """Fetch the JavaScript page, then a listing page, in one headless Chrome.

    Args:
        sample_site_session: The site that runs for the whole test session.

    Yields:
        The JavaScript page (page 1), the listing page (page 2) and the observer that
        received every report; the browser is closed before the tests run.
    """
    observer = RecordingObserver()
    policy = UrlPolicy(sample_site_session.url("/"))
    recorder = FrameRecorder(observer, (CARD_SELECTOR,))
    source = BrowserPageSource(ChromeDriverFactory(), policy, recorder)
    try:
        source.open()
        script_page = source.fetch(sample_site_session.url("/js/index.html"), 1)
        listing_page = source.fetch(sample_site_session.url("/listing/page-1.html"), 2)
    finally:
        source.close()
    yield script_page, listing_page, observer


class TestBrowserPageSourceWithoutChrome:
    """Checks the page source's own logic with stand-ins for the browser."""

    def test_factory_failure_leaves_nothing_to_close(self) -> None:
        """When Chrome cannot start, ``open()`` raises and ``close()`` still works."""
        source = self._source(FakeDriverFactory(None))
        with pytest.raises(BrowserError):
            source.open()
        source.close()
        with pytest.raises(RuntimeError, match="open"):
            source.fetch(START_URL, 1)

    def test_close_without_open_is_safe(self) -> None:
        """A run that failed before ``open()`` can still call ``close()``, twice."""
        source = self._source(FakeDriverFactory(FakeWebDriver()))
        source.close()
        source.close()

    def test_fetch_before_open_is_a_programming_error(self) -> None:
        """Fetching without a browser is refused before anything is requested."""
        driver = FakeWebDriver()
        source = self._source(FakeDriverFactory(driver))
        with pytest.raises(RuntimeError, match="open"):
            source.fetch(START_URL, 1)
        assert driver.visited == ()

    def test_close_quits_the_browser_once(self) -> None:
        """``close()`` quits the browser ``open()`` started, and only once."""
        driver = FakeWebDriver()
        factory = FakeDriverFactory(driver)
        source = self._source(factory)
        source.open()
        with pytest.raises(RuntimeError, match="already open"):
            source.open()
        source.close()
        source.close()
        assert (factory.create_count, driver.quit_count) == (1, 1)

    def test_refused_address_is_never_loaded(self) -> None:
        """An address on another host is refused before the browser sees it."""
        driver = FakeWebDriver()
        source = self._source(FakeDriverFactory(driver))
        source.open()
        try:
            with pytest.raises(UrlNotAllowedError):
                source.fetch("http://localhost:8765/index.html", 1)
        finally:
            source.close()
        assert driver.visited == ()

    def test_page_that_never_loads_gives_up_after_the_frame_limit(self) -> None:
        """A page stuck loading costs ``MAX_LOADING_FRAMES`` pictures, then a timeout."""
        observer = RecordingObserver()
        driver = FakeWebDriver(ready_state="loading")
        source = self._source(FakeDriverFactory(driver), observer)
        source.open()
        try:
            with pytest.raises(FetchError, match="timed out"):
                source.fetch(START_URL, 1)
        finally:
            source.close()
        assert driver.visited == (START_URL,)
        assert driver.screenshot_count == MAX_LOADING_FRAMES
        stages = [frame.stage for frame in observer.frames]
        assert stages == [FrameStage.LOADING] * MAX_LOADING_FRAMES

    def test_interval_must_be_positive(self) -> None:
        """A zero pause between loading pictures is refused."""
        policy = UrlPolicy(START_URL)
        recorder = FrameRecorder(RecordingObserver(), ())
        with pytest.raises(ValueError, match="positive"):
            BrowserPageSource(FakeDriverFactory(None), policy, recorder, 0.0)

    def _source(
        self, factory: FakeDriverFactory, observer: RecordingObserver | None = None
    ) -> BrowserPageSource:
        """Build a page source for ``START_URL`` that waits only briefly between pictures."""
        recorder = FrameRecorder(observer or RecordingObserver(), (CARD_SELECTOR,))
        policy = UrlPolicy(START_URL)
        return BrowserPageSource(factory, policy, recorder, QUICK_INTERVAL_SECONDS)


@pytest.mark.browser
class TestBrowserPageSourceScraping:
    """Checks pages fetched in a real headless Chrome from the sample site."""

    def test_script_page_has_every_card_after_scrolling(
        self,
        scraped: tuple[FetchedPage, FetchedPage, RecordingObserver],
        sample_site_session: SampleSite,
    ) -> None:
        """The HTML holds the 6 timed and the 3 scrolled-in cards a plain download lacks."""
        script_page, listing_page, _ = scraped
        assert len(Selector(text=script_page.html).css(CARD_SELECTOR)) == 9
        assert len(Selector(text=listing_page.html).css(CARD_SELECTOR)) == 4
        assert script_page.url == sample_site_session.url("/js/index.html")
        assert (script_page.status_code, script_page.page_number) == (200, 1)

    def test_frames_arrive_loading_then_scrolling_then_matched(
        self, scraped: tuple[FetchedPage, FetchedPage, RecordingObserver]
    ) -> None:
        """Each page reports loading frames, scrolling frames, then exactly one matched frame."""
        _, _, observer = scraped
        for page_number in (1, 2):
            stages = [frame.stage for frame in observer.frames if frame.page_number == page_number]
            runs = [
                stage
                for index, stage in enumerate(stages)
                if index == 0 or stages[index - 1] is not stage
            ]
            assert runs == STAGE_ORDER, page_number
            assert stages.count(FrameStage.MATCHED) == 1
        assert all(frame.png.startswith(PNG_SIGNATURE) for frame in observer.frames)
        assert [frame.page_number for frame in observer.frames] == sorted(
            frame.page_number for frame in observer.frames
        )

    def test_matched_count_is_the_number_of_cards(
        self, scraped: tuple[FetchedPage, FetchedPage, RecordingObserver]
    ) -> None:
        """The matched frame of each page counts the elements the selector finds."""
        script_page, listing_page, observer = scraped
        matched = [frame for frame in observer.frames if frame.stage is FrameStage.MATCHED]
        expected = [
            len(Selector(text=page.html).css(CARD_SELECTOR)) for page in (script_page, listing_page)
        ]
        assert [frame.matched_count for frame in matched] == expected == [9, 4]

    def test_html_carries_no_trace_of_the_outline(
        self, scraped: tuple[FetchedPage, FetchedPage, RecordingObserver]
    ) -> None:
        """The outline drawn for the picture is gone from the returned HTML."""
        for page in scraped[:2]:
            assert "outline" not in page.html
            assert OUTLINE_STYLE not in page.html
            assert Selector(text=page.html).css(f"{CARD_SELECTOR}[style]") == []


@pytest.mark.browser
class TestBrowserPageSourceFailures:
    """Checks how pages that cannot be used are reported, in a real headless Chrome."""

    def test_offsite_redirect_is_refused_and_close_still_works(
        self, sample_site: SampleSite
    ) -> None:
        """A redirect to another host raises, nothing is scanned, and the browser closes."""
        observer = RecordingObserver()
        source = self._source(sample_site, observer)
        try:
            source.open()
            with pytest.raises(UrlNotAllowedError, match="localhost"):
                source.fetch(sample_site.url("/redirect/outside"), 1)
        finally:
            source.close()
        source.close()
        assert "/redirect/outside" in sample_site.hits
        assert {frame.stage for frame in observer.frames} == {FrameStage.LOADING}

    def test_refused_connection_is_a_fetch_error_and_the_run_can_go_on(
        self, sample_site: SampleSite
    ) -> None:
        """Chrome's own error page becomes ``FetchError``; the next page still loads."""
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            closed_port = probe.getsockname()[1]
        source = self._source(sample_site, RecordingObserver())
        try:
            source.open()
            with pytest.raises(FetchError, match="error page"):
                source.fetch(f"http://127.0.0.1:{closed_port}/", 1)
            page = source.fetch(sample_site.url("/listing/page-1.html"), 1)
        finally:
            source.close()
        assert len(Selector(text=page.html).css(CARD_SELECTOR)) == 4

    def _source(self, sample_site: SampleSite, observer: RecordingObserver) -> BrowserPageSource:
        """Build a Chrome page source for the sample site."""
        recorder = FrameRecorder(observer, (CARD_SELECTOR,))
        return BrowserPageSource(ChromeDriverFactory(), UrlPolicy(sample_site.url("/")), recorder)
