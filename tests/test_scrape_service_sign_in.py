import io
import threading
from typing import Final

import pytest
import requests

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.console_observer import ConsoleObserver
from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.crawl.crawl_plan import CrawlPlan
from scrapelab.core.crawl.job_planner import JobPlanner
from scrapelab.core.crawl.scrape_service import ScrapeService
from scrapelab.core.crawl.sign_in_gate import SignInGate
from scrapelab.core.errors import BrowserError, UrlNotAllowedError
from scrapelab.core.limits import SIGN_IN_TIMEOUT_SECONDS
from scrapelab.core.models import (
    DatasetKind,
    ExtractMode,
    FetchMode,
    LogLevel,
    RobotsVerdict,
    RunStatus,
    ScrapeJob,
)
from scrapelab.core.policy.robots_gate import RobotsGate
from scrapelab.core.policy.robots_rule_finder import RobotsRuleFinder
from scrapelab.core.policy.url_policy import UrlPolicy
from scrapelab.core.sources.browser_page_source import BrowserPageSource
from scrapelab.core.sources.frame_recorder import FrameRecorder
from scrapelab.core.sources.page_source import PageSource
from tests.support.fake_driver_factory import FakeDriverFactory
from tests.support.fake_page_source import FakePageSource
from tests.support.fake_web_driver import FakeWebDriver
from tests.support.recording_observer import (
    FRAME_EVENT,
    PAGE_EVENT,
    SIGN_IN_EVENT,
    RecordingObserver,
)

START_URL: Final[str] = "https://shop.example.com/account/orders"
OTHER_SITE_URL: Final[str] = "https://elsewhere.example.org/login"
SIGN_IN_JOB: Final[ScrapeJob] = ScrapeJob(
    start_url=START_URL,
    fetch_mode=FetchMode.BROWSER_WINDOW,
    extract_mode=ExtractMode.AUTO,
    auto_kinds=frozenset({DatasetKind.HEADINGS}),
    item_selector="",
    fields=(),
    next_page="",
    max_pages=1,
    delay_seconds=1.0,
    sign_in_first=True,
)
SHORT_TIMEOUT_SECONDS: Final[float] = 0.2
STOP_AFTER_SECONDS: Final[float] = 0.2
JOIN_TIMEOUT_SECONDS: Final[float] = 5.0
TEN_MINUTES_MESSAGE: Final[str] = "Nobody pressed Continue within 10 minutes, so the run stopped."
SHORT_TIMEOUT_MESSAGE: Final[str] = (
    "Nobody pressed Continue within 0.2 seconds, so the run stopped."
)
NO_WINDOW_WORDS: Final[str] = "no window to sign in with"


class AllowingRobotsGate(RobotsGate):
    """A robots gate that allows every address without downloading anything."""

    def check(self, url: str) -> RobotsVerdict:
        """Allow the address.

        Args:
            url: The address about to be requested.

        Returns:
            An allowing verdict for the address as given, with no rule.
        """
        return RobotsVerdict(url=url, allowed=True, robots_url="", rule="")


class BrowserPlanner(JobPlanner):
    """Plans like the real planner around a fake browser, with robots.txt allowing all.

    The page source is the real ``BrowserPageSource``, so ``present()`` and ``fetch()``
    work on the fake browser as on Chrome.

    Attributes:
        window: The factory of the browser with a window, or one that only says it has none.
    """

    def __init__(
        self, session: requests.Session, driver: FakeWebDriver, show_window: bool = True
    ) -> None:
        """Create a planner whose window factory hands out the given fake browser.

        Args:
            session: Passed on to the real planner; nothing is downloaded with it.
            driver: The fake browser every run gets.
            show_window: Whether the window factory says its browsers have a window.
        """
        self.window = FakeDriverFactory(driver, show_window=show_window)
        super().__init__(session, FakeDriverFactory(None), self.window)

    def plan(self, job: ScrapeJob, observer: CrawlObserver, cancel: CancelFlag) -> CrawlPlan:
        """Build the real plan, then replace its robots gate with one that allows all.

        Args:
            job: What the test asks for.
            observer: Receives the preview pictures.
            cancel: The run's stop request.

        Returns:
            The real plan with an ``AllowingRobotsGate``.
        """
        real = super().plan(job, observer, cancel)
        robots = AllowingRobotsGate(
            requests.Session(), UrlPolicy(job.start_url), RobotsRuleFinder(), cancel
        )
        return CrawlPlan(robots, real.source, real.extractors, real.paginator)


class GivenSourcePlanner(BrowserPlanner):
    """A browser planner that swaps in a given page source, such as one without a window."""

    def __init__(self, session: requests.Session, source: PageSource) -> None:
        """Create a planner that hands out one given page source.

        Args:
            session: Passed on to the real planner; nothing is downloaded with it.
            source: The page source every plan uses.
        """
        super().__init__(session, FakeWebDriver())
        self._given_source = source

    def plan(self, job: ScrapeJob, observer: CrawlObserver, cancel: CancelFlag) -> CrawlPlan:
        """Build the plan, then replace its page source.

        Args:
            job: What the test asks for.
            observer: Receives the preview pictures.
            cancel: The run's stop request.

        Returns:
            The plan with the given page source.
        """
        real = super().plan(job, observer, cancel)
        return CrawlPlan(real.robots, self._given_source, real.extractors, real.paginator)


class WatchingGate(SignInGate):
    """A gate that notes what the browser and the observer had seen when the run reached it.

    Attributes:
        visited_at_wait: The addresses the browser was sent to before the wait.
        screenshots_at_wait: The pictures taken before the wait.
        reads_at_wait: The HTML reads before the wait.
        events_at_wait: The observer's reports before the wait.
    """

    def __init__(
        self, driver: FakeWebDriver, observer: RecordingObserver, opens: bool = True
    ) -> None:
        """Create a gate that watches one browser and one observer.

        Args:
            driver: The fake browser of the run.
            observer: The run's observer.
            opens: True to open as soon as the run waits, as if Continue were pressed at
                once; False to say at once that the time is up.
        """
        super().__init__()
        self._driver: Final[FakeWebDriver] = driver
        self._observer: Final[RecordingObserver] = observer
        self._opens: Final[bool] = opens
        self.visited_at_wait: tuple[str, ...] = ()
        self.screenshots_at_wait = -1
        self.reads_at_wait = -1
        self.events_at_wait: tuple[str, ...] = ()

    def wait(self, cancel: CancelFlag, timeout_seconds: float) -> bool:
        """Note what was seen so far, then open or report the time as up.

        Args:
            cancel: The run's stop request.
            timeout_seconds: The time the service allows.

        Returns:
            True when this gate opens, False when it reports the time as up.
        """
        self.visited_at_wait = self._driver.visited
        self.screenshots_at_wait = self._driver.screenshot_count
        self.reads_at_wait = self._driver.page_source_reads
        self.events_at_wait = self._observer.events
        if not self._opens:
            return False
        self.open()
        return super().wait(cancel, timeout_seconds)


class TestSignInRun:
    """Checks a run that waits for the user to sign in before it reads anything."""

    def test_presents_reports_waits_then_fetches_the_start_address_again(self) -> None:
        """The order is present, sign_in_requested, wait, fetch; nothing is read before."""
        driver = FakeWebDriver()
        observer = RecordingObserver()
        gate = WatchingGate(driver, observer)
        service = ScrapeService(BrowserPlanner(requests.Session(), driver))
        result = service.run(SIGN_IN_JOB, observer, CancelFlag(), gate)
        assert result.status is RunStatus.COMPLETED, result.message
        assert gate.visited_at_wait == (START_URL,)
        assert (gate.screenshots_at_wait, gate.reads_at_wait) == (0, 0)
        assert gate.events_at_wait[-2:] == (SIGN_IN_EVENT, "log")
        assert FRAME_EVENT not in gate.events_at_wait
        assert PAGE_EVENT not in gate.events_at_wait
        assert observer.sign_in_urls == (START_URL,)
        assert driver.visited == (START_URL, START_URL)
        assert driver.screenshot_count > 0
        assert observer.events.index(SIGN_IN_EVENT) < observer.events.index(FRAME_EVENT)
        assert driver.quit_count == 1
        waiting = [line for line in observer.messages_at(LogLevel.INFO) if "sign in" in line]
        assert len(waiting) == 1 and START_URL in waiting[0]

    def test_stop_during_the_wait_ends_the_run_cancelled(self) -> None:
        """Stop pressed while the user signs in ends the run, and nothing was read."""
        driver = FakeWebDriver()
        observer = RecordingObserver()
        cancel = CancelFlag()
        service = ScrapeService(BrowserPlanner(requests.Session(), driver))
        timer = threading.Timer(STOP_AFTER_SECONDS, cancel.cancel)
        timer.start()
        result = service.run(SIGN_IN_JOB, observer, cancel, SignInGate())
        timer.join(JOIN_TIMEOUT_SECONDS)
        assert result.status is RunStatus.CANCELLED, result.message
        assert driver.visited == (START_URL,)
        assert (driver.screenshot_count, driver.page_source_reads) == (0, 0)
        assert driver.quit_count == 1

    def test_time_up_ends_the_run_failed_with_the_message(self) -> None:
        """A sign-in nobody finishes ends the run after the short timeout a test sets."""
        driver = FakeWebDriver()
        planner = BrowserPlanner(requests.Session(), driver)
        service = ScrapeService(planner, sign_in_timeout_seconds=SHORT_TIMEOUT_SECONDS)
        result = service.run(SIGN_IN_JOB, RecordingObserver(), CancelFlag(), SignInGate())
        assert result.status is RunStatus.FAILED
        assert result.message == SHORT_TIMEOUT_MESSAGE
        assert (driver.visited, driver.screenshot_count) == ((START_URL,), 0)
        assert driver.quit_count == 1

    def test_declared_timeout_is_told_in_minutes(self) -> None:
        """With the declared ten minutes, the message names them."""
        driver = FakeWebDriver()
        observer = RecordingObserver()
        gate = WatchingGate(driver, observer, opens=False)
        service = ScrapeService(BrowserPlanner(requests.Session(), driver))
        result = service.run(SIGN_IN_JOB, observer, CancelFlag(), gate)
        assert SIGN_IN_TIMEOUT_SECONDS == 600.0
        assert (result.status, result.message) == (RunStatus.FAILED, TEN_MINUTES_MESSAGE)

    def test_job_that_signs_in_needs_a_gate(self) -> None:
        """Without a gate nobody could ever let the run go on."""
        service = ScrapeService(BrowserPlanner(requests.Session(), FakeWebDriver()))
        with pytest.raises(ValueError, match="SignInGate"):
            service.run(SIGN_IN_JOB, RecordingObserver(), CancelFlag())

    @pytest.mark.parametrize("seconds", [0.0, SIGN_IN_TIMEOUT_SECONDS + 1])
    def test_timeout_outside_the_declared_range_is_refused(self, seconds: float) -> None:
        """A test may shorten the wait, never remove or lengthen it."""
        with pytest.raises(ValueError, match="sign_in_timeout_seconds"):
            ScrapeService(BrowserPlanner(requests.Session(), FakeWebDriver()), seconds)

    def test_source_without_a_window_fails_cleanly(self) -> None:
        """Plain HTTP has no window to sign in with: the run fails with that reason."""
        source = FakePageSource({START_URL: "<h1>Orders</h1>"})
        service = ScrapeService(GivenSourcePlanner(requests.Session(), source))
        result = service.run(SIGN_IN_JOB, RecordingObserver(), CancelFlag(), SignInGate())
        assert result.status is RunStatus.FAILED
        assert NO_WINDOW_WORDS in result.message
        assert source.calls == ("open", "close")

    def test_hidden_chrome_refuses_to_present(self) -> None:
        """A browser without a window on the screen is never sent to the sign-in page."""
        driver = FakeWebDriver()
        planner = BrowserPlanner(requests.Session(), driver, show_window=False)
        service = ScrapeService(planner)
        result = service.run(SIGN_IN_JOB, RecordingObserver(), CancelFlag(), SignInGate())
        assert result.status is RunStatus.FAILED
        assert "hidden" in result.message
        assert driver.visited == ()


class TestBrowserPageSourcePresent:
    """Checks how the browser source shows a page for signing in."""

    def test_navigates_without_reading_or_taking_a_picture(self) -> None:
        """``present()`` only sends the browser to the address."""
        driver = FakeWebDriver()
        source = self._source(driver, show_window=True)
        source.open()
        source.present(START_URL)
        source.close()
        assert driver.visited == (START_URL,)
        assert (driver.screenshot_count, driver.page_source_reads) == (0, 0)
        assert driver.scripts_run == ()

    def test_address_on_another_site_is_refused(self) -> None:
        """The policy checks the address before the browser is sent anywhere."""
        driver = FakeWebDriver()
        source = self._source(driver, show_window=True)
        source.open()
        with pytest.raises(UrlNotAllowedError):
            source.present(OTHER_SITE_URL)
        source.close()
        assert driver.visited == ()

    def test_source_without_a_window_refuses(self) -> None:
        """Hidden Chrome has no window to sign in with."""
        driver = FakeWebDriver()
        source = self._source(driver, show_window=False)
        source.open()
        with pytest.raises(BrowserError, match="hidden"):
            source.present(START_URL)
        source.close()
        assert driver.visited == ()

    def test_base_page_source_refuses(self) -> None:
        """A source that does not say otherwise cannot show a page to sign in."""
        with pytest.raises(BrowserError, match=NO_WINDOW_WORDS):
            FakePageSource({}).present(START_URL)

    @staticmethod
    def _source(driver: FakeWebDriver, show_window: bool) -> BrowserPageSource:
        """Build a browser source on a fake browser for a run that starts at ``START_URL``."""
        policy = UrlPolicy(START_URL)
        cancel = CancelFlag()
        robots = AllowingRobotsGate(requests.Session(), policy, RobotsRuleFinder(), cancel)
        recorder = FrameRecorder(RecordingObserver(), (), policy)
        factory = FakeDriverFactory(driver, show_window=show_window)
        return BrowserPageSource(factory, policy, robots, recorder, cancel)


class TestConsoleObserverSignIn:
    """Checks the line the console prints while a run waits for a sign-in."""

    def test_prints_one_line_with_the_address(self) -> None:
        """The person at the console is told where to sign in."""
        stream = io.StringIO()
        ConsoleObserver(stream).sign_in_requested(START_URL)
        lines = stream.getvalue().splitlines()
        assert len(lines) == 1 and START_URL in lines[0]
