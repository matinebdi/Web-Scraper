import logging
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Final

import pytest
import requests
from parsel import Selector
from urllib3.connectionpool import HTTPConnectionPool
from urllib3.exceptions import MaxRetryError, ReadTimeoutError

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.errors import (
    BrowserError,
    FetchError,
    RobotsDisallowedError,
    RunCancelledError,
    UrlNotAllowedError,
)
from scrapelab.core.limits import (
    DRIVER_COMMAND_TIMEOUT_SECONDS,
    MAX_LOADING_FRAMES,
    PAGE_LOAD_TIMEOUT_SECONDS,
)
from scrapelab.core.models import FetchedPage, FrameStage
from scrapelab.core.policy.robots_gate import RobotsGate
from scrapelab.core.policy.robots_rule_finder import RobotsRuleFinder
from scrapelab.core.policy.url_policy import UrlPolicy
from scrapelab.core.sources.browser_page_source import (
    LOADING_STEP_TIMEOUT_SECONDS,
    BrowserPageSource,
)
from scrapelab.core.sources.chrome_driver_factory import ChromeDriverFactory
from scrapelab.core.sources.frame_recorder import OUTLINE_STYLE, FrameRecorder
from scrapelab.core.sources.guarded_chrome import GuardedChrome
from tests.support.fake_driver_factory import FakeDriverFactory
from tests.support.fake_web_driver import PNG_SIGNATURE, FakeWebDriver
from tests.support.recording_observer import RecordingObserver
from tests.support.sample_site import SampleSite
from tests.support.wandering_web_driver import WanderingWebDriver

START_URL: Final[str] = "http://127.0.0.1:8765/index.html"
OTHER_SITE_URL: Final[str] = "http://localhost:8765/index.html"
CARD_SELECTOR: Final[str] = "article.card"
QUICK_INTERVAL_SECONDS: Final[float] = 0.001
SHORT_LOAD_TIMEOUT_SECONDS: Final[float] = 0.2
DEADLINE_INTERVAL_SECONDS: Final[float] = 0.05
LONG_INTERVAL_SECONDS: Final[float] = 10.0
STOP_AFTER_SECONDS: Final[float] = 0.3
PROMPT_SECONDS: Final[float] = 3.0
SLOW_PAGE_SECONDS: Final[float] = 20.0
ROBOTS_PATH: Final[str] = "/robots.txt"
SOURCE_LOGGER: Final[str] = "scrapelab.core.sources.browser_page_source"
HUNG_COMMAND: Final[ReadTimeoutError] = ReadTimeoutError(
    HTTPConnectionPool("127.0.0.1", 9), "/session/1/screenshot", "Read timed out."
)
BUSY_PAGE: Final[str] = "busy.html"
BUSY_PAGE_HTML: Final[str] = (
    "<html><body><h1>busy</h1><script>"
    "addEventListener('load', () => setTimeout(() => { while (true) {} }, 500));"
    "</script></body></html>"
)
HANG_BOUND_SECONDS: Final[float] = DRIVER_COMMAND_TIMEOUT_SECONDS + 5.0
BUSY_STOP_AFTER_SECONDS: Final[float] = 3.0
QUICK_CLOSE_SECONDS: Final[float] = 5.0
STAGE_ORDER: Final[list[FrameStage]] = [
    FrameStage.LOADING,
    FrameStage.SCROLLING,
    FrameStage.MATCHED,
]


@pytest.fixture
def http_session() -> Iterator[requests.Session]:
    """Hand a test a real HTTP session for its robots.txt gate and close it afterwards.

    Yields:
        A new ``requests.Session``.
    """
    with requests.Session() as session:
        yield session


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
    recorder = FrameRecorder(observer, (CARD_SELECTOR,), policy)
    with requests.Session() as session:
        robots = RobotsGate(session, policy, RobotsRuleFinder())
        source = BrowserPageSource(ChromeDriverFactory(), policy, robots, recorder, CancelFlag())
        try:
            source.open()
            script_page = source.fetch(sample_site_session.url("/js/index.html"), 1)
            listing_page = source.fetch(sample_site_session.url("/listing/page-1.html"), 2)
        finally:
            source.close()
    yield script_page, listing_page, observer


class TestBrowserPageSourceWithoutChrome:
    """Checks the page source's own logic with stand-ins for the browser."""

    def test_factory_failure_leaves_nothing_to_close(self, http_session: requests.Session) -> None:
        """When Chrome cannot start, ``open()`` raises and ``close()`` still works."""
        source = self._source(FakeDriverFactory(None), http_session)
        with pytest.raises(BrowserError):
            source.open()
        source.close()
        with pytest.raises(RuntimeError, match="open"):
            source.fetch(START_URL, 1)

    def test_close_without_open_is_safe(self, http_session: requests.Session) -> None:
        """A run that failed before ``open()`` can still call ``close()``, twice."""
        source = self._source(FakeDriverFactory(FakeWebDriver()), http_session)
        source.close()
        source.close()

    def test_fetch_before_open_is_a_programming_error(self, http_session: requests.Session) -> None:
        """Fetching without a browser is refused before anything is requested."""
        driver = FakeWebDriver()
        source = self._source(FakeDriverFactory(driver), http_session)
        with pytest.raises(RuntimeError, match="open"):
            source.fetch(START_URL, 1)
        assert driver.visited == ()

    def test_close_quits_the_browser_once(self, http_session: requests.Session) -> None:
        """``close()`` quits the browser ``open()`` started, and only once."""
        driver = FakeWebDriver()
        factory = FakeDriverFactory(driver)
        source = self._source(factory, http_session)
        source.open()
        with pytest.raises(RuntimeError, match="already open"):
            source.open()
        source.close()
        source.close()
        assert (factory.create_count, driver.quit_count) == (1, 1)

    def test_loaded_page_is_scanned_then_read_once(self, http_session: requests.Session) -> None:
        """A page that loads reports every stage and hands over its HTML, read once."""
        observer = RecordingObserver()
        driver = FakeWebDriver(loading_steps=2)
        source = self._source(FakeDriverFactory(driver), http_session, observer)
        page = self._fetch_once(source, START_URL)
        assert (page.url, page.status_code, page.page_number) == (START_URL, 200, 1)
        stages = [frame.stage for frame in observer.frames]
        assert stages == [FrameStage.LOADING] * 3 + [FrameStage.SCROLLING, FrameStage.MATCHED]
        assert driver.page_source_reads == 1
        assert driver.script_timeouts == (LOADING_STEP_TIMEOUT_SECONDS, PAGE_LOAD_TIMEOUT_SECONDS)

    def test_uncommitted_steps_take_no_picture(self, http_session: requests.Session) -> None:
        """While Chrome has not committed the navigation, no picture is taken."""
        observer = RecordingObserver()
        driver = FakeWebDriver(uncommitted_steps=3)
        source = self._source(FakeDriverFactory(driver), http_session, observer)
        self._fetch_once(source, START_URL)
        assert driver.ready_state_reads == 4
        assert [frame.stage for frame in observer.frames][:1] == [FrameStage.LOADING]
        assert driver.screenshot_count == len(observer.frames) == 3

    def test_refused_address_is_never_loaded(self, http_session: requests.Session) -> None:
        """An address on another host is refused before the browser sees it."""
        driver = FakeWebDriver()
        source = self._source(FakeDriverFactory(driver), http_session)
        with pytest.raises(UrlNotAllowedError):
            self._fetch_once(source, OTHER_SITE_URL)
        assert driver.visited == ()

    def test_page_that_leaves_the_site_while_loading_is_never_pictured(
        self, http_session: requests.Session
    ) -> None:
        """An address on another host mid-load raises before its picture or HTML is taken."""
        observer = RecordingObserver()
        driver = FakeWebDriver(loading_steps=5, addresses=(START_URL, START_URL, OTHER_SITE_URL))
        source = self._source(FakeDriverFactory(driver), http_session, observer)
        with pytest.raises(UrlNotAllowedError, match="localhost"):
            self._fetch_once(source, START_URL)
        assert [frame.page_url for frame in observer.frames] == [START_URL, START_URL]
        assert driver.screenshot_count == 2
        assert driver.page_source_reads == 0

    def test_page_that_leaves_the_site_while_scanned_is_never_pictured_there(
        self, http_session: requests.Session
    ) -> None:
        """A page that moves to another site after loading gets no scan picture, and is refused.

        The loading step reads the address three times (the page source, the recorder,
        the error-page check); from the fourth read on the browser shows another site.
        """
        observer = RecordingObserver()
        driver = WanderingWebDriver(3, OTHER_SITE_URL)
        source = self._source(FakeDriverFactory(driver), http_session, observer)
        with pytest.raises(UrlNotAllowedError, match="localhost"):
            self._fetch_once(source, START_URL)
        assert [frame.stage for frame in observer.frames] == [FrameStage.LOADING]
        assert [frame.page_url for frame in observer.frames] == [START_URL]
        assert driver.screenshot_count == 1

    def test_page_that_never_loads_gives_up_after_the_frame_limit(
        self, http_session: requests.Session
    ) -> None:
        """A page stuck loading costs ``MAX_LOADING_FRAMES`` pictures, then a timeout."""
        observer = RecordingObserver()
        driver = FakeWebDriver(ready_state="loading")
        source = self._source(FakeDriverFactory(driver), http_session, observer)
        with pytest.raises(FetchError, match="timed out"):
            self._fetch_once(source, START_URL)
        assert driver.visited == (START_URL,)
        assert driver.screenshot_count == MAX_LOADING_FRAMES
        stages = [frame.stage for frame in observer.frames]
        assert stages == [FrameStage.LOADING] * MAX_LOADING_FRAMES

    def test_page_that_never_loads_gives_up_at_the_deadline(
        self, http_session: requests.Session
    ) -> None:
        """The clock ends the wait before the frame limit when the steps are slow."""
        driver = FakeWebDriver(ready_state="loading")
        policy = UrlPolicy(START_URL)
        recorder = FrameRecorder(RecordingObserver(), (), policy)
        robots = RobotsGate(http_session, policy, RobotsRuleFinder())
        source = BrowserPageSource(
            FakeDriverFactory(driver),
            policy,
            robots,
            recorder,
            CancelFlag(),
            DEADLINE_INTERVAL_SECONDS,
            SHORT_LOAD_TIMEOUT_SECONDS,
        )
        began = time.monotonic()
        with pytest.raises(FetchError, match=f"{SHORT_LOAD_TIMEOUT_SECONDS} s"):
            self._fetch_once(source, START_URL)
        assert time.monotonic() - began < PROMPT_SECONDS
        assert 1 <= driver.screenshot_count < MAX_LOADING_FRAMES
        assert driver.page_source_reads == 0

    def test_stop_during_loading_ends_the_wait_at_once(
        self, http_session: requests.Session
    ) -> None:
        """A Stop pressed during a long pause between loading steps ends it promptly."""
        driver = FakeWebDriver(ready_state="loading")
        cancel = CancelFlag()
        source = self._source(
            FakeDriverFactory(driver), http_session, interval=LONG_INTERVAL_SECONDS, cancel=cancel
        )
        timer = threading.Timer(STOP_AFTER_SECONDS, cancel.cancel)
        began = time.monotonic()
        timer.start()
        try:
            with pytest.raises(RunCancelledError, match="loading"):
                self._fetch_once(source, START_URL)
        finally:
            timer.cancel()
        assert time.monotonic() - began < PROMPT_SECONDS
        assert driver.page_source_reads == 0

    def test_stop_before_fetch_loads_nothing(self, http_session: requests.Session) -> None:
        """A run already stopped does not start loading the page."""
        driver = FakeWebDriver()
        cancel = CancelFlag()
        cancel.cancel()
        source = self._source(FakeDriverFactory(driver), http_session, cancel=cancel)
        with pytest.raises(RunCancelledError):
            self._fetch_once(source, START_URL)
        assert driver.visited == ()

    @pytest.mark.parametrize(
        "error",
        [
            MaxRetryError(HTTPConnectionPool("127.0.0.1", 9), "/session", None),
            ConnectionResetError("chromedriver went away"),
        ],
    )
    def test_lost_chromedriver_is_a_browser_error(
        self, http_session: requests.Session, error: Exception
    ) -> None:
        """``urllib3`` errors and ``OSError`` from a dead chromedriver become ``BrowserError``."""
        driver = FakeWebDriver(command_error=error)
        source = self._source(FakeDriverFactory(driver), http_session)
        with pytest.raises(BrowserError, match="chromedriver did not answer") as raised:
            self._fetch_once(source, START_URL)
        assert raised.value.__cause__ is error
        assert driver.quit_count == 1

    def test_hung_picture_after_stop_ends_as_cancelled(
        self, http_session: requests.Session
    ) -> None:
        """A Stop pressed while a loading picture hangs gives ``RunCancelledError``."""
        cancel = CancelFlag()
        driver = FakeWebDriver(screenshot_error=HUNG_COMMAND, stop_on_screenshot=cancel)
        source = self._source(FakeDriverFactory(driver), http_session, cancel=cancel)
        with pytest.raises(RunCancelledError) as raised:
            self._fetch_once(source, START_URL)
        assert raised.value.__cause__ is HUNG_COMMAND
        assert driver.page_source_reads == 0

    def test_hung_picture_without_stop_is_a_browser_error(
        self, http_session: requests.Session
    ) -> None:
        """A loading picture chromedriver never answers ends the fetch, nothing more is sent."""
        driver = FakeWebDriver(loading_steps=3, screenshot_error=HUNG_COMMAND)
        source = self._source(FakeDriverFactory(driver), http_session)
        with pytest.raises(BrowserError, match="chromedriver did not answer"):
            self._fetch_once(source, START_URL)
        assert (driver.screenshot_count, driver.ready_state_reads) == (1, 1)
        assert driver.quit_count == 1

    def test_failed_command_after_stop_ends_as_cancelled(
        self, http_session: requests.Session
    ) -> None:
        """Any browser command that fails once Stop was pressed gives ``RunCancelledError``."""
        cancel = CancelFlag()
        error = ConnectionResetError("chromedriver went away")
        driver = FakeWebDriver(stop_on_screenshot=cancel, error_after_stop=error)
        source = self._source(FakeDriverFactory(driver), http_session, cancel=cancel)
        with pytest.raises(RunCancelledError, match="Chrome was working on") as raised:
            self._fetch_once(source, START_URL)
        assert raised.value.__cause__ is error

    def test_close_logs_a_failing_quit_and_does_not_raise(
        self, http_session: requests.Session, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A browser that cannot be quit is a warning in ``logging``, never an exception."""
        error = MaxRetryError(HTTPConnectionPool("127.0.0.1", 9), "/session", None)
        driver = FakeWebDriver(quit_error=error)
        source = self._source(FakeDriverFactory(driver), http_session)
        source.open()
        with caplog.at_level(logging.WARNING, logger=SOURCE_LOGGER):
            source.close()
        assert driver.quit_count == 1
        assert [record.levelno for record in caplog.records] == [logging.WARNING]
        assert "did not quit cleanly" in caplog.records[0].getMessage()

    def test_interval_must_be_positive(self, http_session: requests.Session) -> None:
        """A zero pause between loading pictures is refused."""
        with pytest.raises(ValueError, match="positive"):
            self._source(FakeDriverFactory(None), http_session, interval=0.0)

    @pytest.mark.parametrize("seconds", [0.0, PAGE_LOAD_TIMEOUT_SECONDS + 1])
    def test_load_timeout_must_be_in_range(
        self, http_session: requests.Session, seconds: float
    ) -> None:
        """The wait for a page is positive and at most ``PAGE_LOAD_TIMEOUT_SECONDS``."""
        policy = UrlPolicy(START_URL)
        robots = RobotsGate(http_session, policy, RobotsRuleFinder())
        recorder = FrameRecorder(RecordingObserver(), (), policy)
        with pytest.raises(ValueError, match="load_timeout_seconds"):
            BrowserPageSource(
                FakeDriverFactory(None), policy, robots, recorder, CancelFlag(), 0.1, seconds
            )

    def _fetch_once(self, source: BrowserPageSource, url: str) -> FetchedPage:
        """Open the source, fetch one page as page 1, and close the source again."""
        source.open()
        try:
            return source.fetch(url, 1)
        finally:
            source.close()

    def _source(
        self,
        factory: FakeDriverFactory,
        session: requests.Session,
        observer: RecordingObserver | None = None,
        interval: float = QUICK_INTERVAL_SECONDS,
        cancel: CancelFlag | None = None,
    ) -> BrowserPageSource:
        """Build a page source for ``START_URL`` that waits only briefly between pictures."""
        policy = UrlPolicy(START_URL)
        recorder = FrameRecorder(observer or RecordingObserver(), (CARD_SELECTOR,), policy)
        robots = RobotsGate(session, policy, RobotsRuleFinder())
        return BrowserPageSource(
            factory, policy, robots, recorder, cancel or CancelFlag(), interval
        )


class TestBrowserPageSourceRobots:
    """Checks robots.txt for the address a page ends on, with a real gate and a fake browser."""

    def test_refused_final_address_is_never_scanned_or_read(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A page that ends on an address robots.txt refuses raises with the verdict."""
        observer = RecordingObserver()
        staff_url = sample_site.url("/private/staff.html")
        driver = FakeWebDriver(loading_steps=1, addresses=(staff_url,))
        source = self._source(sample_site, http_session, driver, observer)
        with pytest.raises(RobotsDisallowedError) as raised:
            self._fetch_once(source, sample_site.url("/index.html"))
        assert raised.value.verdict.url == staff_url
        assert raised.value.verdict.rule == "User-agent: *\nDisallow: /private/"
        assert driver.page_source_reads == 0
        assert {frame.stage for frame in observer.frames} == {FrameStage.LOADING}
        assert sample_site.hits == (ROBOTS_PATH,)

    def test_allowed_final_address_is_returned(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A page that ends on an address robots.txt allows is read with that address."""
        open_url = sample_site.url("/private/open.html")
        driver = FakeWebDriver(addresses=(open_url,))
        source = self._source(sample_site, http_session, driver, RecordingObserver())
        page = self._fetch_once(source, sample_site.url("/index.html"))
        assert page.url == open_url
        assert driver.page_source_reads == 1
        assert sample_site.hits == (ROBOTS_PATH,)

    def test_page_that_stays_put_does_not_ask_robots(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """robots.txt is asked only when the page moved; the crawl asked about the address."""
        driver = FakeWebDriver()
        source = self._source(sample_site, http_session, driver, RecordingObserver())
        self._fetch_once(source, sample_site.url("/index.html"))
        assert sample_site.hits == ()

    def _fetch_once(self, source: BrowserPageSource, url: str) -> FetchedPage:
        """Open the source, fetch one page as page 1, and close the source again."""
        source.open()
        try:
            return source.fetch(url, 1)
        finally:
            source.close()

    def _source(
        self,
        sample_site: SampleSite,
        session: requests.Session,
        driver: FakeWebDriver,
        observer: RecordingObserver,
    ) -> BrowserPageSource:
        """Build a page source for the sample site around a browser stand-in."""
        policy = UrlPolicy(sample_site.url("/"))
        robots = RobotsGate(session, policy, RobotsRuleFinder())
        recorder = FrameRecorder(observer, (CARD_SELECTOR,), policy)
        factory = FakeDriverFactory(driver)
        return BrowserPageSource(
            factory, policy, robots, recorder, CancelFlag(), QUICK_INTERVAL_SECONDS
        )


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

    def test_offsite_redirect_is_refused_without_a_picture(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A redirect to another host raises before any picture, and the browser closes."""
        observer = RecordingObserver()
        source = self._source(sample_site.url("/"), http_session, observer, CancelFlag())
        try:
            source.open()
            with pytest.raises(UrlNotAllowedError, match="localhost"):
                source.fetch(sample_site.url("/redirect/outside"), 1)
        finally:
            source.close()
        source.close()
        assert "/redirect/outside" in sample_site.hits
        assert observer.frames == ()

    def test_refused_connection_is_a_fetch_error_and_the_browser_goes_on(
        self, http_session: requests.Session
    ) -> None:
        """Chrome's own error page becomes ``FetchError``, again on the next try."""
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            closed_port = probe.getsockname()[1]
        address = f"http://127.0.0.1:{closed_port}/"
        source = self._source(address, http_session, RecordingObserver(), CancelFlag())
        try:
            source.open()
            for page_number in (1, 2):
                with pytest.raises(FetchError, match="error page"):
                    source.fetch(address, page_number)
        finally:
            source.close()

    def test_stop_while_a_slow_server_answers_ends_promptly(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A Stop while the server has not answered yet ends the fetch within seconds."""
        sample_site.set_slow_seconds(SLOW_PAGE_SECONDS)
        observer = RecordingObserver()
        cancel = CancelFlag()
        source = self._source(sample_site.url("/"), http_session, observer, cancel)
        timer = threading.Timer(STOP_AFTER_SECONDS, cancel.cancel)
        try:
            source.open()
            began = time.monotonic()
            timer.start()
            with pytest.raises(RunCancelledError):
                source.fetch(sample_site.url("/slow"), 1)
            elapsed = time.monotonic() - began
        finally:
            timer.cancel()
            source.close()
        assert elapsed < PROMPT_SECONDS
        assert FrameStage.MATCHED not in {frame.stage for frame in observer.frames}

    def _source(
        self,
        start_url: str,
        session: requests.Session,
        observer: RecordingObserver,
        cancel: CancelFlag,
    ) -> BrowserPageSource:
        """Build a Chrome page source for a run that starts at an address."""
        policy = UrlPolicy(start_url)
        robots = RobotsGate(session, policy, RobotsRuleFinder())
        recorder = FrameRecorder(observer, (CARD_SELECTOR,), policy)
        return BrowserPageSource(ChromeDriverFactory(), policy, robots, recorder, cancel)


@pytest.mark.browser
class TestBrowserPageSourceBusyPage:
    """Checks a page whose JavaScript keeps Chrome busy for ever, in a real headless Chrome."""

    def test_busy_page_fails_once_and_close_ends_chrome(
        self, tmp_path: Path, http_session: requests.Session
    ) -> None:
        """Without Stop the fetch fails after one command timeout; ``close()`` ends Chrome."""
        driver, elapsed, error = self._fetch_busy(tmp_path, http_session, None)
        assert isinstance(error, BrowserError)
        assert not isinstance(error, RunCancelledError)
        assert elapsed < HANG_BOUND_SECONDS
        self._assert_browser_ended(driver)

    def test_stop_during_the_hang_ends_as_cancelled(
        self, tmp_path: Path, http_session: requests.Session
    ) -> None:
        """A Stop pressed while the page hangs ends the fetch with ``RunCancelledError``."""
        driver, elapsed, error = self._fetch_busy(tmp_path, http_session, BUSY_STOP_AFTER_SECONDS)
        assert isinstance(error, RunCancelledError)
        assert elapsed < HANG_BOUND_SECONDS
        self._assert_browser_ended(driver)

    def _fetch_busy(
        self, folder: Path, session: requests.Session, stop_after: float | None
    ) -> tuple[GuardedChrome, float, Exception]:
        """Fetch the busy page in a real Chrome, pressing Stop after a delay when given.

        Returns:
            The browser (still open), the seconds ``fetch()`` took and the error it raised.

        Raises:
            AssertionError: If ``fetch()`` returns instead of raising.
        """
        (folder / BUSY_PAGE).write_text(BUSY_PAGE_HTML, encoding="utf-8")
        site = SampleSite(folder)
        site.start()
        try:
            driver = ChromeDriverFactory().create()
            assert isinstance(driver, GuardedChrome)
            cancel = CancelFlag()
            policy = UrlPolicy(site.url("/"))
            robots = RobotsGate(session, policy, RobotsRuleFinder())
            recorder = FrameRecorder(RecordingObserver(), ("h1",), policy)
            source = BrowserPageSource(FakeDriverFactory(driver), policy, robots, recorder, cancel)
            source.open()
            timer = threading.Timer(stop_after or 0.0, cancel.cancel)
            began = time.monotonic()
            if stop_after is not None:
                timer.start()
            try:
                source.fetch(site.url(f"/{BUSY_PAGE}"), 1)
            except (BrowserError, FetchError, RunCancelledError) as error:
                elapsed = time.monotonic() - began
                self._close_and_time(source)
                return driver, elapsed, error
            finally:
                timer.cancel()
                source.close()
        finally:
            site.stop()
        raise AssertionError("the busy page was fetched")

    def _close_and_time(self, source: BrowserPageSource) -> None:
        """Close the source and check that closing a hung browser takes only moments."""
        began = time.monotonic()
        source.close()
        assert time.monotonic() - began < QUICK_CLOSE_SECONDS

    def _assert_browser_ended(self, driver: GuardedChrome) -> None:
        """Check that chromedriver has exited and Chrome no longer listens for commands."""
        assert driver.is_given_up
        process = driver.service.process
        assert process is not None
        assert process.poll() is not None
        address = driver.capabilities["goog:chromeOptions"]["debuggerAddress"]
        host, _, port = str(address).rpartition(":")
        with pytest.raises(OSError):
            socket.create_connection((host, int(port)), timeout=PROMPT_SECONDS).close()
