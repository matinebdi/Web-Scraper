from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from selenium.common.exceptions import WebDriverException
from selenium.webdriver import Chrome, ChromeOptions
from selenium.webdriver.remote.webdriver import WebDriver

from scrapelab.core.errors import BrowserError
from scrapelab.core.limits import (
    PAGE_LOAD_TIMEOUT_SECONDS,
    PREVIEW_WINDOW_HEIGHT,
    PREVIEW_WINDOW_WIDTH,
    USER_AGENT,
)
from scrapelab.core.sources.driver_factory import DriverFactory

MILLISECONDS_PER_SECOND: Final[int] = 1_000
PAGE_LOAD_STRATEGY: Final[str] = "none"
CHROME_ARGUMENTS: Final[tuple[str, ...]] = (
    "--headless=new",
    f"--window-size={PREVIEW_WINDOW_WIDTH},{PREVIEW_WINDOW_HEIGHT}",
    f"--user-agent={USER_AGENT}",
)
TIMEOUTS_MILLISECONDS: Final[Mapping[str, int]] = MappingProxyType(
    {
        "pageLoad": round(PAGE_LOAD_TIMEOUT_SECONDS * MILLISECONDS_PER_SECOND),
        "script": round(PAGE_LOAD_TIMEOUT_SECONDS * MILLISECONDS_PER_SECOND),
    }
)
VIEWPORT_COMMAND: Final[str] = "Emulation.setDeviceMetricsOverride"
VIEWPORT_METRICS: Final[Mapping[str, object]] = MappingProxyType(
    {
        "width": PREVIEW_WINDOW_WIDTH,
        "height": PREVIEW_WINDOW_HEIGHT,
        "deviceScaleFactor": 1,
        "mobile": False,
    }
)


class ChromeDriverFactory(DriverFactory):
    """Starts headless Chrome for one run, set to hand control back while a page loads.

    The window is ``PREVIEW_WINDOW_WIDTH`` by ``PREVIEW_WINDOW_HEIGHT`` and so is the visible
    page area, so every preview picture and every scroll step has that size. Requests carry
    ``USER_AGENT``. With the page-load strategy ``"none"``, ``driver.get()`` returns at once,
    which lets the caller take pictures while the page is still loading; page loads and
    scripts are bounded by ``PAGE_LOAD_TIMEOUT_SECONDS``.

    Creating the factory starts and downloads nothing; Chrome is started, and chromedriver
    located by Selenium Manager, only when ``create()`` is called.
    """

    def create(self) -> WebDriver:
        """Start headless Chrome.

        The caller owns the browser and must call its ``quit()`` when done.

        Returns:
            A running headless Chrome, ready to load pages.

        Raises:
            BrowserError: If Chrome or chromedriver cannot be found or started, or the
                browser refuses the preview window size.
        """
        try:
            driver = Chrome(options=self._options())
        except WebDriverException as error:
            raise BrowserError(f"headless Chrome could not be started: {error.msg}") from error
        except OSError as error:
            raise BrowserError(f"chromedriver could not be run: {error}") from error
        try:
            driver.execute_cdp_cmd(VIEWPORT_COMMAND, dict(VIEWPORT_METRICS))
        except WebDriverException as error:
            driver.quit()
            message = f"headless Chrome refused the preview window size: {error.msg}"
            raise BrowserError(message) from error
        return driver

    def _options(self) -> ChromeOptions:
        """Build the declared start-up options: headless, window size, user agent, timeouts."""
        options = ChromeOptions()
        for argument in CHROME_ARGUMENTS:
            options.add_argument(argument)
        options.page_load_strategy = PAGE_LOAD_STRATEGY
        options.timeouts = dict(TIMEOUTS_MILLISECONDS)
        return options
