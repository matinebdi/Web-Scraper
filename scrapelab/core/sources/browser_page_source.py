from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Final

from selenium.common.exceptions import TimeoutException, WebDriverException
from urllib3.exceptions import HTTPError

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.errors import (
    BrowserError,
    DataLimitError,
    FetchError,
    RobotsDisallowedError,
    RunCancelledError,
    ScraperError,
)
from scrapelab.core.limits import (
    MAX_LOADING_FRAMES,
    MAX_RESPONSE_BYTES,
    PAGE_LOAD_TIMEOUT_SECONDS,
    PREVIEW_FRAME_INTERVAL_SECONDS,
)
from scrapelab.core.models import FetchedPage, FrameStage
from scrapelab.core.policy.robots_gate import RobotsGate
from scrapelab.core.policy.url_policy import UrlPolicy
from scrapelab.core.sources.driver_factory import DriverFactory
from scrapelab.core.sources.frame_recorder import FrameRecorder
from scrapelab.core.sources.page_source import PageSource

if TYPE_CHECKING:
    from selenium.webdriver.remote.webdriver import WebDriver

BROWSER_STATUS_CODE: Final[int] = 200
READY_STATE_SCRIPT: Final[str] = "return document.readyState;"
DOCUMENT_URL_SCRIPT: Final[str] = "return document.URL;"
LOADED_STATE: Final[str] = "complete"
CHROME_ERROR_PREFIX: Final[str] = "chrome-error://"
LOADING_STEP_TIMEOUT_SECONDS: Final[float] = 1.0
DRIVER_ERRORS: Final[tuple[type[Exception], ...]] = (WebDriverException, HTTPError, OSError)
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class BrowserPageSource(PageSource):
    """Loads pages in Chrome, hidden or in its own window, so pages built by JavaScript can be read.

    One browser serves the whole run: ``open()`` starts it and ``close()`` quits it. For each
    page, ``fetch()`` checks the address and starts loading it. Then, at every loading step,
    it reads the document's state and the address the browser shows, checks that address
    with the policy and only then takes a ``LOADING`` picture, so no picture of a page on
    another site is ever reported.

    Timing of the loading steps, all bounds declared:

    - Chrome answers no command about a page until the server has answered and the
      navigation is committed. While loading, Chrome's script timeout is lowered to
      ``LOADING_STEP_TIMEOUT_SECONDS``, so a step's ready-state read gives up after that
      long; such a step takes no picture and the page counts as still loading. Once the
      page is loaded, the script timeout is put back to ``PAGE_LOAD_TIMEOUT_SECONDS``.
    - Between steps the source pauses ``frame_interval_seconds``; a Stop ends the pause at
      once with ``RunCancelledError``. So a Stop is answered within about one step: at most
      ``LOADING_STEP_TIMEOUT_SECONDS`` plus one address read and one picture.
    - The wait ends when the document is complete, when ``load_timeout_seconds`` (measured
      on a monotonic clock from the moment the page is requested) have passed, or after
      ``MAX_LOADING_FRAMES`` steps, whichever comes first. So at most ``MAX_LOADING_FRAMES``
      loading pictures are taken. The clock is checked between steps, so a step that has
      begun is finished first.
    - Every single command to the browser is also bounded by
      ``DRIVER_COMMAND_TIMEOUT_SECONDS`` (set by ``ChromeDriverFactory``, with no retry); a
      command that takes longer counts as a failed browser, and the page is given up: no
      further command is sent to it, and ``close()`` ends the browser.

    A page whose JavaScript keeps Chrome busy, such as an endless loop, makes the browser
    answer nothing. A Stop is only looked at during pauses and when a command ends, so then
    it is answered when the command in flight gives up: at worst
    ``DRIVER_COMMAND_TIMEOUT_SECONDS`` (15 s) after the hang began, plus about a second.
    Whenever a command fails or times out after Stop was pressed, ``fetch()`` raises
    ``RunCancelledError``, not ``BrowserError`` or ``FetchError``, so the run ends as
    cancelled. Without a Stop such a page ends with ``BrowserError`` within the same time.

    The pause after each scroll step ends at once on a Stop as well.

    When the browser ends up on another address than the one asked for, as after a
    redirect, robots.txt is asked about that address before the page is scrolled or its HTML
    read. The recorder then scrolls through the page and outlines the matches, and the HTML
    is read once the outline is gone again, so it includes content that appeared while
    scrolling and nothing of the outline.

    Chrome follows redirects and loads a page's scripts, images and fonts by itself, so an
    off-site redirect is noticed only after its request was made; such a page is refused,
    and neither a picture nor its HTML is handed on. Requests Chrome makes for the parts of
    a page are not checked.
    """

    def __init__(
        self,
        driver_factory: DriverFactory,
        policy: UrlPolicy,
        robots: RobotsGate,
        recorder: FrameRecorder,
        cancel: CancelFlag,
        frame_interval_seconds: float = PREVIEW_FRAME_INTERVAL_SECONDS,
        load_timeout_seconds: float = PAGE_LOAD_TIMEOUT_SECONDS,
    ) -> None:
        """Create a page source; no browser is started until ``open()``.

        Args:
            driver_factory: Starts the browser in ``open()``.
            policy: The run's address policy, applied before loading, at every loading step
                and after loading.
            robots: The run's robots.txt gate, asked about the address a page ended on when
                it differs from the address asked for.
            recorder: Takes the preview pictures of each page.
            cancel: The run's stop request; ends the wait for a page at once.
            frame_interval_seconds: Pause between two loading pictures, in seconds. Must be
                positive; tests pass a shorter one so they need not wait.
            load_timeout_seconds: Longest wait for one page to finish loading, in seconds,
                from 0 (excluded) to ``PAGE_LOAD_TIMEOUT_SECONDS``; tests pass a shorter one.

        Raises:
            ValueError: If ``frame_interval_seconds`` is not positive, or
                ``load_timeout_seconds`` is out of range.
        """
        if not frame_interval_seconds > 0:
            message = f"frame_interval_seconds must be positive, got {frame_interval_seconds}"
            raise ValueError(message)
        if not 0 < load_timeout_seconds <= PAGE_LOAD_TIMEOUT_SECONDS:
            message = f"load_timeout_seconds must be in (0, {PAGE_LOAD_TIMEOUT_SECONDS}]"
            raise ValueError(f"{message}, got {load_timeout_seconds}")
        self._driver_factory: Final[DriverFactory] = driver_factory
        self._policy: Final[UrlPolicy] = policy
        self._robots: Final[RobotsGate] = robots
        self._recorder: Final[FrameRecorder] = recorder
        self._cancel: Final[CancelFlag] = cancel
        self._frame_interval_seconds: Final[float] = frame_interval_seconds
        self._load_timeout_seconds: Final[float] = load_timeout_seconds
        self._driver: WebDriver | None = None

    def open(self) -> None:
        """Start the browser for this run.

        Raises:
            RuntimeError: If the source is already open.
            BrowserError: If Chrome cannot be started.
        """
        if self._driver is not None:
            raise RuntimeError("the browser page source is already open")
        self._driver = self._driver_factory.create()

    def fetch(self, url: str, page_number: int) -> FetchedPage:
        """Load one page in the browser and return its HTML as it stands after scrolling.

        Args:
            url: Absolute address of the page; checked again by the policy here.
            page_number: Position of the page in the run, starting at 1.

        Returns:
            The page with its final address, status 200 and the HTML of the document.

        Raises:
            RuntimeError: If ``open()`` has not been called, or ``close()`` was.
            ValueError: If ``page_number`` is below 1.
            UrlNotAllowedError: If the address is refused, or the browser shows an address
                the policy refuses at any loading step or afterwards, such as another site
                after a redirect.
            RobotsDisallowedError: If the page ended on another address than the one asked
                for and robots.txt does not allow it.
            RobotsUnavailableError: If robots.txt has to be asked and cannot be read.
            RunCancelledError: If the run was stopped before or while the page loaded or
                was scrolled, or a browser command failed or timed out after it was stopped.
            FetchError: If the page does not finish loading within ``load_timeout_seconds``
                or ``MAX_LOADING_FRAMES`` steps, Chrome times out, or Chrome shows its own
                error page instead, as for a refused connection.
            BrowserError: If Chrome fails in any other way while working on the page, or the
                connection to chromedriver is lost or does not answer in time.
            DataLimitError: If the HTML is larger than ``MAX_RESPONSE_BYTES``.
        """
        driver = self._driver
        if driver is None:
            raise RuntimeError("call open() before fetch()")
        if page_number < 1:
            raise ValueError(f"page_number starts at 1, got {page_number}")
        address = self._policy.check(url)
        if self._cancel.is_cancelled:
            raise RunCancelledError(f"stopped before {address} was loaded")
        self._set_script_timeout(driver, LOADING_STEP_TIMEOUT_SECONDS, address)
        deadline = time.monotonic() + self._load_timeout_seconds
        try:
            driver.get(address)
        except DRIVER_ERRORS as error:
            raise self._failure(error, address) from error
        loaded_url = self._wait_until_loaded(driver, address, page_number, deadline)
        self._set_script_timeout(driver, PAGE_LOAD_TIMEOUT_SECONDS, loaded_url)
        self._check_robots(address, loaded_url)
        self._recorder.scan(driver, loaded_url, page_number, self._cancel)
        return self._read_page(driver, address, loaded_url, page_number)

    @property
    def driver(self) -> WebDriver:
        """The open browser, for a caller that works on a page ``load()`` left in it.

        Raises:
            RuntimeError: If ``open()`` has not been called, or ``close()`` was.
        """
        if self._driver is None:
            raise RuntimeError("call open() before using the browser")
        return self._driver

    def load(self, url: str) -> str:
        """Load one page with every check of ``fetch()``, but take no picture and read nothing.

        The page is loaded and waited for as ``fetch()`` does, with the same bounds: the
        address is checked by the policy before loading and at every loading step,
        Chrome's own error pages are refused, and an address the page ended on other than
        the one asked for must be allowed by robots.txt. The page is not scrolled, no
        picture is taken and its HTML is not read; it stays in the browser for the caller.

        Args:
            url: Absolute address of the page; checked by the policy here.

        Returns:
            The address the loaded page shows, normalised by the policy.

        Raises:
            RuntimeError: If ``open()`` has not been called, or ``close()`` was.
            UrlNotAllowedError: If the policy refuses the address, or the browser shows an
                address the policy refuses at any loading step or afterwards.
            RobotsDisallowedError: If the page ended on another address than the one asked
                for and robots.txt does not allow it.
            RobotsUnavailableError: If robots.txt has to be asked and cannot be read.
            RunCancelledError: If the stop request was raised before or while the page
                loaded, or a browser command failed after it was.
            FetchError: If the page does not finish loading in time, Chrome times out, or
                Chrome shows its own error page instead.
            BrowserError: If Chrome fails in any other way, or chromedriver is lost.
        """
        driver = self.driver
        address = self._policy.check(url)
        if self._cancel.is_cancelled:
            raise RunCancelledError(f"stopped before {address} was loaded")
        self._set_script_timeout(driver, LOADING_STEP_TIMEOUT_SECONDS, address)
        deadline = time.monotonic() + self._load_timeout_seconds
        try:
            driver.get(address)
        except DRIVER_ERRORS as error:
            raise self._failure(error, address) from error
        loaded_url = self._wait_until_loaded(driver, address, None, deadline)
        self._set_script_timeout(driver, PAGE_LOAD_TIMEOUT_SECONDS, loaded_url)
        self._check_robots(address, loaded_url)
        return loaded_url

    def present(self, url: str) -> None:
        """Show a page in Chrome's window for the user to sign in, without reading it.

        The browser is sent to the address and the call returns at once: it does not wait
        for the page, read it or take a picture. Nothing further is sent to the browser
        until the run goes on with ``fetch()``, which loads the address anew.

        Args:
            url: Absolute address of the page; checked by the policy here.

        Raises:
            RuntimeError: If ``open()`` has not been called, or ``close()`` was.
            BrowserError: If the source's browser has no window on the screen, or Chrome
                fails to start loading the page.
            UrlNotAllowedError: If the policy refuses the address.
            RunCancelledError: If the run was stopped before or while the page was asked for.
        """
        if not self._driver_factory.show_window:
            message = "Chrome runs hidden in this way of loading pages, so there is no window"
            raise BrowserError(f"{message} to sign in with; choose Chrome, in its own window")
        driver = self._driver
        if driver is None:
            raise RuntimeError("call open() before present()")
        address = self._policy.check(url)
        if self._cancel.is_cancelled:
            raise RunCancelledError(f"stopped before {address} was shown for signing in")
        try:
            driver.get(address)
        except DRIVER_ERRORS as error:
            raise self._failure(error, address) from error

    def close(self) -> None:
        """Quit the browser; safe to call when ``open()`` failed or was never called.

        Never raises, so it can run in a ``finally`` without hiding the error that made the
        run close. A browser given up because a command was not answered is ended with all
        its processes at once (``GuardedChrome``), without waiting for it again. A browser
        that does not quit cleanly, or a chromedriver that can no longer be reached, is
        reported as a warning through Python's ``logging`` (logger
        ``scrapelab.core.sources.browser_page_source``), not in the run's activity log.
        """
        driver = self._driver
        self._driver = None
        if driver is None:
            return
        try:
            driver.quit()
        except DRIVER_ERRORS as error:
            LOGGER.warning("Chrome did not quit cleanly: %s", error)

    def _wait_until_loaded(
        self, driver: WebDriver, address: str, page_number: int | None, deadline: float
    ) -> str:
        """Take a ``LOADING`` picture per step until the document is complete.

        Each step reads the document's state first. That read waits until Chrome has
        committed the navigation, at most ``LOADING_STEP_TIMEOUT_SECONDS``; a step whose
        read gives up takes no picture, since the browser would still show the page before.
        A step that gets an answer checks the address the browser shows, and only takes the
        picture when the policy accepts it.

        Args:
            driver: The browser loading the page.
            address: The address asked for, already accepted by the policy.
            page_number: Position of the page in the run, starting at 1; None takes no
                picture, as for ``load()``.
            deadline: ``time.monotonic()`` value after which the wait gives up.

        Returns:
            The address the loaded page shows, normalised by the policy.

        Raises:
            UrlNotAllowedError: If the browser shows an address the policy refuses.
            RunCancelledError: If the run is stopped during a pause between steps.
            FetchError: If the document is not complete by the deadline or after
                ``MAX_LOADING_FRAMES`` steps, or Chrome shows its own error page.
            BrowserError: If the browser cannot report the document's state or address.
        """
        for _ in range(MAX_LOADING_FRAMES):
            state = self._ready_state(driver, address)
            if state is not None:
                shown = self._shown_address(driver, address)
                if page_number is not None:
                    stage = FrameStage.LOADING
                    self._recorder.capture(driver, shown, page_number, stage, self._cancel)
                if state == LOADED_STATE:
                    self._check_not_error_page(driver, address)
                    return shown
            self._pause(address, deadline)
        message = f"{address} did not finish loading within {MAX_LOADING_FRAMES} steps"
        raise FetchError(f"{message} (timed out)")

    def _ready_state(self, driver: WebDriver, address: str) -> object:
        """Read the document's state, or None while Chrome has not committed the navigation.

        Raises:
            BrowserError: If the browser fails in any other way.
        """
        try:
            return driver.execute_script(READY_STATE_SCRIPT)
        except TimeoutException:
            return None
        except DRIVER_ERRORS as error:
            raise self._failure(error, address) from error

    def _pause(self, address: str, deadline: float) -> None:
        """Wait before the next loading step, unless the deadline has passed or Stop comes.

        Raises:
            FetchError: If the deadline has passed.
            RunCancelledError: If the run is stopped before or during the pause.
        """
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            message = f"{address} did not finish loading within"
            raise FetchError(f"{message} {self._load_timeout_seconds} s (timed out)")
        if self._cancel.wait(min(self._frame_interval_seconds, remaining)):
            raise RunCancelledError(f"stopped while {address} was loading")

    def _set_script_timeout(self, driver: WebDriver, seconds: float, address: str) -> None:
        """Set how long Chrome waits for a script, including the wait for a navigation.

        Raises:
            BrowserError: If the browser refuses the setting or cannot be reached.
        """
        try:
            driver.set_script_timeout(seconds)
        except DRIVER_ERRORS as error:
            raise self._failure(error, address) from error

    def _check_not_error_page(self, driver: WebDriver, address: str) -> None:
        """Make sure the loaded document is the page, not Chrome's own error page.

        Raises:
            FetchError: If Chrome shows its own error page instead of the page.
            BrowserError: If the browser cannot report the document's address.
        """
        document_url = self._script(driver, DOCUMENT_URL_SCRIPT, address)
        if not isinstance(document_url, str):
            raise BrowserError(f"Chrome gave no document address for {address}")
        if document_url.startswith(CHROME_ERROR_PREFIX):
            raise FetchError(f"Chrome could not load {address}; it showed an error page")

    def _check_robots(self, address: str, final_url: str) -> None:
        """Ask robots.txt about the address a page ended on, if it is not the one asked for.

        Raises:
            RobotsDisallowedError: If robots.txt does not allow the final address.
            RobotsUnavailableError: If robots.txt cannot be read.
            UrlNotAllowedError: If the policy refuses the final address.
        """
        if final_url == address:
            return
        verdict = self._robots.check(final_url)
        if not verdict.allowed:
            raise RobotsDisallowedError(verdict)

    def _read_page(
        self, driver: WebDriver, address: str, loaded_url: str, page_number: int
    ) -> FetchedPage:
        """Read the HTML, then check the address once more, since the page ran while scanned.

        The HTML is handed on only when the address the browser shows after reading it is
        still allowed by the policy and, if it moved, by robots.txt.

        Raises:
            UrlNotAllowedError: If the page moved to an address the policy refuses.
            RobotsDisallowedError: If the page moved to an address robots.txt refuses.
            DataLimitError: If the HTML is larger than ``MAX_RESPONSE_BYTES``.
            BrowserError: If the browser cannot hand over the HTML or its address.
        """
        try:
            html = driver.page_source
        except DRIVER_ERRORS as error:
            raise self._failure(error, loaded_url) from error
        final_url = self._shown_address(driver, loaded_url)
        if final_url != loaded_url:
            self._check_robots(address, final_url)
        if len(html.encode("utf-8", errors="surrogatepass")) > MAX_RESPONSE_BYTES:
            raise DataLimitError(f"{final_url} is larger than {MAX_RESPONSE_BYTES} bytes")
        return FetchedPage(final_url, BROWSER_STATUS_CODE, html, page_number)

    def _shown_address(self, driver: WebDriver, address: str) -> str:
        """Ask the browser for the address it shows and check it with the policy.

        Returns:
            The address, normalised by the policy.

        Raises:
            UrlNotAllowedError: If the policy refuses the address.
            FetchError: If the browser times out or shows its own error page.
            BrowserError: If the browser fails otherwise.
        """
        try:
            current = driver.current_url
        except DRIVER_ERRORS as error:
            raise self._failure(error, address) from error
        if current.startswith(CHROME_ERROR_PREFIX):
            raise FetchError(f"Chrome could not load {address}; it showed an error page")
        return self._policy.check(current)

    def _script(self, driver: WebDriver, script: str, address: str) -> object:
        """Run one fixed script in the page and return its answer.

        Raises:
            FetchError: If the browser times out.
            BrowserError: If the browser fails otherwise.
        """
        try:
            return driver.execute_script(script)
        except DRIVER_ERRORS as error:
            raise self._failure(error, address) from error

    def _failure(self, error: Exception, address: str) -> ScraperError:
        """Translate a driver error into a project error.

        After Stop was pressed every failure is a ``RunCancelledError``, so a stopped run
        ends as cancelled even when the command it was waiting for failed. Otherwise Chrome's
        own timeout is a ``FetchError``, and every other Selenium error, and a lost or silent
        connection to chromedriver (``urllib3`` errors and ``OSError``), is a
        ``BrowserError``.
        """
        if self._cancel.is_cancelled:
            return RunCancelledError(f"stopped while Chrome was working on {address}: {error}")
        if isinstance(error, TimeoutException):
            return FetchError(f"{address} timed out in Chrome: {error.msg}")
        if isinstance(error, WebDriverException):
            return BrowserError(f"Chrome failed while working on {address}: {error.msg}")
        message = "chromedriver did not answer or could not be reached while working on"
        return BrowserError(f"{message} {address}: {error}")
