import time
from collections.abc import Iterator
from typing import Final

import pytest
from parsel import Selector
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from urllib3.connectionpool import HTTPConnectionPool
from urllib3.exceptions import MaxRetryError, ReadTimeoutError

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.errors import BrowserError, RunCancelledError
from scrapelab.core.limits import MAX_HIGHLIGHTED_ELEMENTS, MAX_SCREENSHOT_BYTES, MAX_SCROLL_STEPS
from scrapelab.core.models import FrameStage, LogLevel
from scrapelab.core.policy.url_policy import UrlPolicy
from scrapelab.core.sources.chrome_driver_factory import ChromeDriverFactory
from scrapelab.core.sources.frame_recorder import (
    OUTLINE_SCRIPT,
    OUTLINE_STYLE,
    REMOVE_OUTLINE_SCRIPT,
    SCROLL_SCRIPT,
    FrameRecorder,
)
from tests.support.fake_web_driver import PNG_SIGNATURE, FakeWebDriver
from tests.support.recording_observer import RecordingObserver
from tests.support.sample_site import SampleSite
from tests.support.wandering_web_driver import WanderingWebDriver

PAGE_URL: Final[str] = "http://127.0.0.1/page.html"
POLICY: Final[UrlPolicy] = UrlPolicy(PAGE_URL)
OTHER_SITE_URL: Final[str] = "http://other.example/elsewhere.html"
BLANK_PAGE: Final[str] = "about:blank"
HUNG_COMMAND: Final[ReadTimeoutError] = ReadTimeoutError(
    HTTPConnectionPool("127.0.0.1", 9), "/session/1/screenshot", "Read timed out."
)
CARD_SELECTOR: Final[str] = "article.card"
LOAD_STEPS: Final[int] = 50
LOAD_PAUSE_SECONDS: Final[float] = 0.1
EXTRA_ELEMENTS: Final[int] = MAX_HIGHLIGHTED_ELEMENTS + 100
ADD_ELEMENTS_SCRIPT: Final[str] = (
    "for (let i = 0; i < arguments[0]; i++) {"
    " const p = document.createElement('p'); p.className = 'extra'; p.textContent = i;"
    " document.body.appendChild(p); }"
)
FIRST_CARD_STYLE: Final[str] = "color: rgb(200, 0, 0);"
SET_STYLE_SCRIPT: Final[str] = (
    "document.querySelector('article.card').setAttribute('style', arguments[0]);"
)
GET_STYLE_SCRIPT: Final[str] = (
    "return document.querySelector('article.card').getAttribute('style');"
)


class AddresslessWebDriver(FakeWebDriver):
    """A browser stand-in that cannot tell which address it shows, as a closed window."""

    @property
    def current_url(self) -> str:
        """Fail like Chrome whose window was closed.

        Raises:
            WebDriverException: Always.
        """
        raise WebDriverException("no such window (fake)")


@pytest.fixture(scope="module")
def chrome() -> Iterator[WebDriver]:
    """Start one headless Chrome for every browser test in this file.

    Yields:
        The running browser; it is quit after the last test of the module.
    """
    driver = ChromeDriverFactory().create()
    try:
        yield driver
    finally:
        driver.quit()


class TestFrameRecorderCapture:
    """Checks ``capture`` against a browser stand-in, without Chrome."""

    def test_picture_is_reported_at_once(self) -> None:
        """One capture hands one frame, labelled as asked, to the observer."""
        observer = RecordingObserver()
        recorder = FrameRecorder(observer, (), POLICY)
        recorder.capture(FakeWebDriver(), PAGE_URL, 3, FrameStage.LOADING, CancelFlag())
        assert observer.events == ("frame",)
        frame = observer.frames[0]
        assert (frame.page_url, frame.page_number, frame.stage) == (PAGE_URL, 3, FrameStage.LOADING)
        assert frame.png.startswith(PNG_SIGNATURE)
        assert frame.matched_count == 0

    def test_oversized_picture_is_skipped_with_a_warning(self) -> None:
        """A picture over ``MAX_SCREENSHOT_BYTES`` is logged, not sent."""
        observer = RecordingObserver()
        driver = FakeWebDriver(screenshot=PNG_SIGNATURE + b"x" * MAX_SCREENSHOT_BYTES)
        recorder = FrameRecorder(observer, (), POLICY)
        recorder.capture(driver, PAGE_URL, 1, FrameStage.LOADING, CancelFlag())
        assert observer.frames == ()
        warnings = observer.messages_at(LogLevel.WARNING)
        assert len(warnings) == 1
        assert str(MAX_SCREENSHOT_BYTES) in warnings[0]

    def test_picture_at_the_limit_is_sent(self) -> None:
        """A picture of exactly ``MAX_SCREENSHOT_BYTES`` is still sent."""
        observer = RecordingObserver()
        png = PNG_SIGNATURE + b"x" * (MAX_SCREENSHOT_BYTES - len(PNG_SIGNATURE))
        driver = FakeWebDriver(screenshot=png)
        recorder = FrameRecorder(observer, (), POLICY)
        recorder.capture(driver, PAGE_URL, 1, FrameStage.LOADING, CancelFlag())
        assert len(observer.frames) == 1

    def test_screenshot_failure_is_logged_and_not_raised(self) -> None:
        """A browser that cannot take a picture costs a warning, not the run."""
        observer = RecordingObserver()
        driver = FakeWebDriver(screenshot_error=WebDriverException("tab crashed"))
        recorder = FrameRecorder(observer, (), POLICY)
        recorder.capture(driver, PAGE_URL, 2, FrameStage.LOADING, CancelFlag())
        assert observer.frames == ()
        assert observer.messages_at(LogLevel.WARNING) == (
            "No preview picture of page 2: tab crashed",
        )

    @pytest.mark.parametrize(
        "error",
        [
            MaxRetryError(HTTPConnectionPool("127.0.0.1", 9), "/session", None),
            ConnectionRefusedError("chromedriver is gone"),
        ],
    )
    def test_lost_chromedriver_is_a_browser_error(self, error: Exception) -> None:
        """A dead chromedriver is not a skipped picture: it raises ``BrowserError``."""
        observer = RecordingObserver()
        driver = FakeWebDriver(command_error=error)
        recorder = FrameRecorder(observer, (), POLICY)
        with pytest.raises(BrowserError, match="chromedriver did not answer") as raised:
            recorder.capture(driver, PAGE_URL, 1, FrameStage.LOADING, CancelFlag())
        assert raised.value.__cause__ is error
        assert observer.events == ()

    def test_hung_command_after_stop_is_a_cancellation(self) -> None:
        """A screenshot chromedriver never answers raises ``RunCancelledError`` after Stop."""
        cancel = CancelFlag()
        driver = FakeWebDriver(screenshot_error=HUNG_COMMAND, stop_on_screenshot=cancel)
        recorder = FrameRecorder(RecordingObserver(), (), POLICY)
        with pytest.raises(RunCancelledError, match="stopped") as raised:
            recorder.capture(driver, PAGE_URL, 1, FrameStage.LOADING, cancel)
        assert raised.value.__cause__ is HUNG_COMMAND

    def test_hung_command_without_stop_is_a_browser_error(self) -> None:
        """A screenshot chromedriver never answers is a lost browser while the run goes on."""
        driver = FakeWebDriver(screenshot_error=HUNG_COMMAND)
        recorder = FrameRecorder(RecordingObserver(), (), POLICY)
        with pytest.raises(BrowserError, match="chromedriver did not answer"):
            recorder.capture(driver, PAGE_URL, 1, FrameStage.LOADING, CancelFlag())

    def test_picture_of_another_site_is_not_taken(self) -> None:
        """A browser showing an address the policy refuses gets no picture and no warning."""
        observer = RecordingObserver()
        driver = WanderingWebDriver(0, OTHER_SITE_URL)
        FrameRecorder(observer, (), POLICY).capture(
            driver, PAGE_URL, 1, FrameStage.LOADING, CancelFlag()
        )
        assert observer.events == ()
        assert driver.screenshot_count == 0

    def test_blank_page_before_the_first_navigation_is_pictured(self) -> None:
        """``about:blank`` is the browser's own empty page, not another site."""
        observer = RecordingObserver()
        driver = WanderingWebDriver(0, BLANK_PAGE)
        FrameRecorder(observer, (), POLICY).capture(
            driver, PAGE_URL, 1, FrameStage.LOADING, CancelFlag()
        )
        assert len(observer.frames) == 1

    def test_unreadable_address_is_a_browser_error(self) -> None:
        """A browser that cannot say which address it shows is a failed browser."""
        driver = AddresslessWebDriver()
        recorder = FrameRecorder(RecordingObserver(), (), POLICY)
        with pytest.raises(BrowserError, match="did not tell which address"):
            recorder.capture(driver, PAGE_URL, 1, FrameStage.LOADING, CancelFlag())
        assert driver.screenshot_count == 0

    def test_unreadable_address_after_stop_is_a_cancellation(self) -> None:
        """After Stop, a failed address read ends the page as cancelled."""
        cancel = CancelFlag()
        cancel.cancel()
        recorder = FrameRecorder(RecordingObserver(), (), POLICY)
        with pytest.raises(RunCancelledError, match="stopped"):
            recorder.capture(AddresslessWebDriver(), PAGE_URL, 1, FrameStage.LOADING, cancel)

    def test_page_number_below_one_is_refused(self) -> None:
        """Pages are numbered from 1."""
        recorder = FrameRecorder(RecordingObserver(), (), POLICY)
        with pytest.raises(ValueError, match="page_number"):
            recorder.capture(FakeWebDriver(), PAGE_URL, 0, FrameStage.LOADING, CancelFlag())

    def test_blank_selector_is_refused(self) -> None:
        """A blank highlight selector is a mistake in the job, caught at once."""
        with pytest.raises(ValueError, match="blank"):
            FrameRecorder(RecordingObserver(), (CARD_SELECTOR, "  "), POLICY)


class TestFrameRecorderScanWithoutChrome:
    """Checks ``scan`` against a browser stand-in, without Chrome."""

    def test_short_page_is_scrolled_once_then_matched(self) -> None:
        """A page that fits in one window gives one scrolling and one matched picture."""
        observer = RecordingObserver()
        recorder = FrameRecorder(observer, (CARD_SELECTOR,), POLICY)
        recorder.scan(FakeWebDriver(), PAGE_URL, 1, CancelFlag())
        stages = [frame.stage for frame in observer.frames]
        assert stages == [FrameStage.SCROLLING, FrameStage.MATCHED]

    def test_stop_during_scrolling_ends_the_scan(self) -> None:
        """A stopped run ends the scan at the first pause, before any picture."""
        observer = RecordingObserver()
        cancel = CancelFlag()
        cancel.cancel()
        driver = FakeWebDriver()
        with pytest.raises(RunCancelledError, match="scrolled"):
            FrameRecorder(observer, (CARD_SELECTOR,), POLICY).scan(driver, PAGE_URL, 1, cancel)
        assert observer.frames == ()
        assert driver.screenshot_count == 0

    def test_hung_screenshot_ends_the_scan_without_another_command(self) -> None:
        """After a command chromedriver did not answer, no script is sent to the page."""
        driver = FakeWebDriver(screenshot_error=HUNG_COMMAND)
        recorder = FrameRecorder(RecordingObserver(), (CARD_SELECTOR,), POLICY)
        with pytest.raises(BrowserError, match="chromedriver did not answer"):
            recorder.scan(driver, PAGE_URL, 1, CancelFlag())
        assert driver.screenshot_count == 1
        assert driver.scripts_run == (SCROLL_SCRIPT,)

    def test_stop_while_a_screenshot_hangs_ends_the_scan_as_cancelled(self) -> None:
        """A Stop pressed during a hung screenshot ends the scan with ``RunCancelledError``."""
        cancel = CancelFlag()
        driver = FakeWebDriver(screenshot_error=HUNG_COMMAND, stop_on_screenshot=cancel)
        recorder = FrameRecorder(RecordingObserver(), (CARD_SELECTOR,), POLICY)
        with pytest.raises(RunCancelledError):
            recorder.scan(driver, PAGE_URL, 1, cancel)
        assert driver.scripts_run == (SCROLL_SCRIPT,)

    def test_outline_is_removed_after_the_matched_picture(self) -> None:
        """A scan that succeeds removes the outline as its last command."""
        driver = FakeWebDriver()
        recorder = FrameRecorder(RecordingObserver(), (CARD_SELECTOR,), POLICY)
        recorder.scan(driver, PAGE_URL, 1, CancelFlag())
        assert driver.scripts_run[-2:] == (OUTLINE_SCRIPT, REMOVE_OUTLINE_SCRIPT)

    def test_page_that_left_the_site_gets_no_picture_and_ends_the_scan(self) -> None:
        """Once the browser shows another site, no picture is taken and no command is sent."""
        observer = RecordingObserver()
        driver = WanderingWebDriver(0, OTHER_SITE_URL)
        FrameRecorder(observer, (CARD_SELECTOR,), POLICY).scan(driver, PAGE_URL, 1, CancelFlag())
        assert observer.frames == ()
        assert driver.screenshot_count == 0
        assert driver.scripts_run == (SCROLL_SCRIPT,)

    def test_page_that_leaves_during_the_scan_keeps_only_earlier_pictures(self) -> None:
        """A page that moves to another site after one picture gets no matched picture.

        The outline is not removed either: no command is sent to the other site's page.
        """
        observer = RecordingObserver()
        driver = WanderingWebDriver(1, OTHER_SITE_URL)
        FrameRecorder(observer, (CARD_SELECTOR,), POLICY).scan(driver, PAGE_URL, 1, CancelFlag())
        assert [frame.stage for frame in observer.frames] == [FrameStage.SCROLLING]
        assert driver.screenshot_count == 1
        assert REMOVE_OUTLINE_SCRIPT not in driver.scripts_run

    def test_every_picture_is_preceded_by_one_address_read(self) -> None:
        """The address is read once before each picture, through the same driver."""
        driver = WanderingWebDriver(MAX_SCROLL_STEPS * 2, OTHER_SITE_URL)
        FrameRecorder(RecordingObserver(), (CARD_SELECTOR,), POLICY).scan(
            driver, PAGE_URL, 1, CancelFlag()
        )
        assert driver.screenshot_count == 2
        assert driver.address_reads == driver.screenshot_count

    def test_lost_chromedriver_while_scrolling_is_a_browser_error(self) -> None:
        """A dead chromedriver during a scan raises ``BrowserError``."""
        driver = FakeWebDriver(command_error=OSError("pipe closed"))
        recorder = FrameRecorder(RecordingObserver(), (CARD_SELECTOR,), POLICY)
        with pytest.raises(BrowserError, match="chromedriver did not answer"):
            recorder.scan(driver, PAGE_URL, 1, CancelFlag())


@pytest.mark.browser
class TestFrameRecorderScan:
    """Checks ``scan`` in a real headless Chrome on the sample site."""

    def test_scrolls_then_reports_one_matched_frame(
        self, chrome: WebDriver, sample_site: SampleSite
    ) -> None:
        """Scrolling frames come first, then one ``MATCHED`` frame counting every card."""
        url = self._load(chrome, sample_site.url("/js/index.html"))
        observer = RecordingObserver()
        recorder = FrameRecorder(observer, (CARD_SELECTOR,), UrlPolicy(url))
        recorder.scan(chrome, url, 1, CancelFlag())
        stages = [frame.stage for frame in observer.frames]
        assert 1 <= stages.count(FrameStage.SCROLLING) <= MAX_SCROLL_STEPS
        assert stages == [FrameStage.SCROLLING] * (len(stages) - 1) + [FrameStage.MATCHED]
        assert all(frame.png.startswith(PNG_SIGNATURE) for frame in observer.frames)
        cards = chrome.find_elements(By.CSS_SELECTOR, CARD_SELECTOR)
        assert len(cards) == 9
        assert observer.frames[-1].matched_count == len(cards)

    def test_outline_is_removed_after_the_picture(
        self, chrome: WebDriver, sample_site: SampleSite
    ) -> None:
        """After a scan the page is back at the top and its HTML shows no outline."""
        url = self._load(chrome, sample_site.url("/listing/page-1.html"))
        chrome.execute_script(SET_STYLE_SCRIPT, FIRST_CARD_STYLE)
        observer = RecordingObserver()
        recorder = FrameRecorder(observer, (CARD_SELECTOR,), UrlPolicy(url))
        recorder.scan(chrome, url, 1, CancelFlag())
        html = chrome.page_source
        assert observer.frames[-1].matched_count == 4
        assert chrome.execute_script(GET_STYLE_SCRIPT) == FIRST_CARD_STYLE
        assert len(Selector(text=html).css("article.card[style]")) == 1
        assert "outline" not in html
        assert OUTLINE_STYLE not in html
        assert chrome.execute_script("return window.scrollY;") == 0

    def test_invalid_selector_is_skipped_with_a_warning(
        self, chrome: WebDriver, sample_site: SampleSite
    ) -> None:
        """A selector Chrome rejects is logged; the valid ones are still outlined."""
        url = self._load(chrome, sample_site.url("/listing/page-1.html"))
        observer = RecordingObserver()
        recorder = FrameRecorder(observer, ("article[", CARD_SELECTOR), UrlPolicy(url))
        recorder.scan(chrome, url, 1, CancelFlag())
        assert observer.frames[-1].matched_count == 4
        warnings = observer.messages_at(LogLevel.WARNING)
        assert any("'article['" in message for message in warnings)

    def test_outlines_at_most_the_declared_number(
        self, chrome: WebDriver, sample_site: SampleSite
    ) -> None:
        """More matches than ``MAX_HIGHLIGHTED_ELEMENTS`` are outlined only up to the limit."""
        url = self._load(chrome, sample_site.url("/listing/page-1.html"))
        chrome.execute_script(ADD_ELEMENTS_SCRIPT, EXTRA_ELEMENTS)
        observer = RecordingObserver()
        recorder = FrameRecorder(observer, ("p.extra", CARD_SELECTOR), UrlPolicy(url))
        recorder.scan(chrome, url, 1, CancelFlag())
        assert observer.frames[-1].matched_count == MAX_HIGHLIGHTED_ELEMENTS
        assert "outline" not in chrome.page_source

    def _load(self, chrome: WebDriver, url: str) -> str:
        """Open a page and wait, a bounded number of short steps, until it is complete.

        Raises:
            TimeoutError: If the page is not complete after ``LOAD_STEPS`` steps.
        """
        chrome.get(url)
        for _ in range(LOAD_STEPS):
            if chrome.execute_script("return document.readyState;") == "complete":
                return url
            time.sleep(LOAD_PAUSE_SECONDS)
        raise TimeoutError(f"{url} did not load")
