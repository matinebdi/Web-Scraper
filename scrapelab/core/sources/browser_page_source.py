from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Final

from selenium.common.exceptions import TimeoutException, WebDriverException

from scrapelab.core.errors import BrowserError, DataLimitError, FetchError, ScraperError
from scrapelab.core.limits import (
    MAX_LOADING_FRAMES,
    MAX_RESPONSE_BYTES,
    PREVIEW_FRAME_INTERVAL_SECONDS,
)
from scrapelab.core.models import FetchedPage, FrameStage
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
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class BrowserPageSource(PageSource):
    """Loads pages in headless Chrome so pages built by JavaScript can be read.

    One browser serves the whole run: ``open()`` starts it and ``close()`` quits it. For each
    page, ``fetch()`` checks the address, starts loading it, and takes a ``LOADING`` picture
    every ``PREVIEW_FRAME_INTERVAL_SECONDS`` until the document is complete, at most
    ``MAX_LOADING_FRAMES`` times. It then checks where the browser ended up, lets the
    ``FrameRecorder`` scroll through the page and outline the matches, and reads the HTML
    once the outline is gone again, so the HTML includes content that appeared while
    scrolling and nothing of the outline.

    Chrome follows redirects by itself, so an off-site redirect is noticed only after it was
    followed; such a page is refused and its HTML is never returned.
    """

    def __init__(
        self,
        driver_factory: DriverFactory,
        policy: UrlPolicy,
        recorder: FrameRecorder,
        frame_interval_seconds: float = PREVIEW_FRAME_INTERVAL_SECONDS,
    ) -> None:
        """Create a page source; no browser is started until ``open()``.

        Args:
            driver_factory: Starts the browser in ``open()``.
            policy: The run's address policy, applied before loading and after loading.
            recorder: Takes the preview pictures of each page.
            frame_interval_seconds: Pause between two loading pictures, in seconds. Must be
                positive; tests pass a shorter one so they need not wait.

        Raises:
            ValueError: If ``frame_interval_seconds`` is not positive.
        """
        if not frame_interval_seconds > 0:
            message = f"frame_interval_seconds must be positive, got {frame_interval_seconds}"
            raise ValueError(message)
        self._driver_factory: Final[DriverFactory] = driver_factory
        self._policy: Final[UrlPolicy] = policy
        self._recorder: Final[FrameRecorder] = recorder
        self._frame_interval_seconds: Final[float] = frame_interval_seconds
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
            UrlNotAllowedError: If the address is refused, or the browser ended up on an
                address the policy refuses, such as another site after a redirect.
            FetchError: If the page does not finish loading within ``MAX_LOADING_FRAMES``
                steps, Chrome times out, or Chrome shows its own error page instead, as for
                a refused connection.
            BrowserError: If Chrome fails in any other way while working on the page.
            DataLimitError: If the HTML is larger than ``MAX_RESPONSE_BYTES``.
        """
        driver = self._driver
        if driver is None:
            raise RuntimeError("call open() before fetch()")
        if page_number < 1:
            raise ValueError(f"page_number starts at 1, got {page_number}")
        address = self._policy.check(url)
        try:
            driver.get(address)
        except WebDriverException as error:
            raise self._failure(error, address) from error
        self._wait_until_loaded(driver, address, page_number)
        loaded_url = self._loaded_address(driver, address)
        self._recorder.scan(driver, loaded_url, page_number)
        return self._read_page(driver, loaded_url, page_number)

    def close(self) -> None:
        """Quit the browser; safe to call when ``open()`` failed or was never called.

        A browser that does not quit cleanly is logged, never raised, so this never hides
        the error that made the run close.
        """
        driver = self._driver
        self._driver = None
        if driver is None:
            return
        try:
            driver.quit()
        except WebDriverException as error:
            LOGGER.warning("Chrome did not quit cleanly: %s", error.msg)

    def _wait_until_loaded(self, driver: WebDriver, address: str, page_number: int) -> None:
        """Take a ``LOADING`` picture per step until the document is complete.

        Each step reads the document's state before taking its picture: the first read
        waits until Chrome has committed the navigation, and a screenshot asked for before
        that point can stall for ten seconds in headless Chrome.

        Raises:
            FetchError: If the document is not complete after ``MAX_LOADING_FRAMES`` steps.
            BrowserError: If the browser cannot report the document's state.
        """
        for _ in range(MAX_LOADING_FRAMES):
            state = self._script(driver, READY_STATE_SCRIPT, address)
            self._recorder.capture(driver, address, page_number, FrameStage.LOADING)
            if state == LOADED_STATE:
                return
            time.sleep(self._frame_interval_seconds)
        message = f"{address} did not finish loading within {MAX_LOADING_FRAMES} steps"
        raise FetchError(f"{message} of {self._frame_interval_seconds} s (timed out)")

    def _loaded_address(self, driver: WebDriver, address: str) -> str:
        """Check where the browser ended up after loading.

        Returns:
            The final address, normalised by the policy.

        Raises:
            FetchError: If Chrome shows its own error page instead of the page.
            UrlNotAllowedError: If the final address is refused by the policy.
            BrowserError: If the browser cannot report its address.
        """
        document_url = self._script(driver, DOCUMENT_URL_SCRIPT, address)
        if not isinstance(document_url, str):
            raise BrowserError(f"Chrome gave no document address for {address}")
        if document_url.startswith(CHROME_ERROR_PREFIX):
            raise FetchError(f"Chrome could not load {address}; it showed an error page")
        return self._policy.check(self._current_url(driver, address))

    def _read_page(self, driver: WebDriver, loaded_url: str, page_number: int) -> FetchedPage:
        """Read the HTML and check the address once more, since the page ran while scanned.

        Raises:
            UrlNotAllowedError: If the page moved to an address the policy refuses.
            DataLimitError: If the HTML is larger than ``MAX_RESPONSE_BYTES``.
            BrowserError: If the browser cannot hand over the HTML or its address.
        """
        try:
            html = driver.page_source
        except WebDriverException as error:
            raise self._failure(error, loaded_url) from error
        final_url = self._policy.check(self._current_url(driver, loaded_url))
        if len(html.encode("utf-8", errors="surrogatepass")) > MAX_RESPONSE_BYTES:
            raise DataLimitError(f"{final_url} is larger than {MAX_RESPONSE_BYTES} bytes")
        return FetchedPage(final_url, BROWSER_STATUS_CODE, html, page_number)

    def _current_url(self, driver: WebDriver, address: str) -> str:
        """Ask the browser for the address it shows.

        Raises:
            FetchError: If the browser times out.
            BrowserError: If the browser fails otherwise.
        """
        try:
            return driver.current_url
        except WebDriverException as error:
            raise self._failure(error, address) from error

    def _script(self, driver: WebDriver, script: str, address: str) -> object:
        """Run one fixed script in the page and return its answer.

        Raises:
            FetchError: If the browser times out.
            BrowserError: If the browser fails otherwise.
        """
        try:
            return driver.execute_script(script)
        except WebDriverException as error:
            raise self._failure(error, address) from error

    def _failure(self, error: WebDriverException, address: str) -> ScraperError:
        """Translate a Selenium error: a timeout is a ``FetchError``, the rest ``BrowserError``."""
        if isinstance(error, TimeoutException):
            return FetchError(f"{address} timed out in Chrome: {error.msg}")
        return BrowserError(f"Chrome failed while working on {address}: {error.msg}")
