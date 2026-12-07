from collections.abc import Iterator

import pytest
from selenium.webdriver.remote.webdriver import WebDriver

from scrapelab.core.limits import (
    PAGE_LOAD_TIMEOUT_SECONDS,
    PREVIEW_WINDOW_HEIGHT,
    PREVIEW_WINDOW_WIDTH,
    USER_AGENT,
)
from scrapelab.core.sources.chrome_driver_factory import ChromeDriverFactory
from scrapelab.core.sources.driver_factory import DriverFactory
from tests.support.fake_web_driver import PNG_SIGNATURE
from tests.support.sample_site import SampleSite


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


class TestChromeDriverFactory:
    """Checks what can be known about the factory without starting a browser."""

    def test_is_a_driver_factory(self) -> None:
        """The factory can be used wherever a ``DriverFactory`` is expected."""
        assert isinstance(ChromeDriverFactory(), DriverFactory)


@pytest.mark.browser
class TestChromeDriverFactoryBrowser:
    """Checks the browser the factory starts against the declared limits."""

    def test_page_area_has_the_declared_size(self, chrome: WebDriver) -> None:
        """The visible page area, and so every picture, is the declared window size."""
        inner = chrome.execute_script("return [window.innerWidth, window.innerHeight];")
        assert inner == [PREVIEW_WINDOW_WIDTH, PREVIEW_WINDOW_HEIGHT]

    def test_runs_headless_with_the_declared_user_agent(
        self, chrome: WebDriver, sample_site: SampleSite
    ) -> None:
        """Pages see ``USER_AGENT``, not the usual ``HeadlessChrome`` string."""
        chrome.get(sample_site.url("/index.html"))
        assert chrome.execute_script("return navigator.userAgent;") == USER_AGENT
        assert "/index.html" in sample_site.hits

    def test_hands_control_back_while_loading(self, chrome: WebDriver) -> None:
        """The page-load strategy is ``none`` and both timeouts are the declared limit."""
        assert chrome.capabilities["pageLoadStrategy"] == "none"
        assert chrome.timeouts.page_load == PAGE_LOAD_TIMEOUT_SECONDS
        assert chrome.timeouts.script == PAGE_LOAD_TIMEOUT_SECONDS

    def test_screenshot_is_a_png(self, chrome: WebDriver) -> None:
        """A screenshot of the started browser is PNG data."""
        assert chrome.get_screenshot_as_png().startswith(PNG_SIGNATURE)
