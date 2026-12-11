import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from selenium.webdriver import Chrome
from selenium.webdriver.remote.remote_connection import RemoteConnection
from selenium.webdriver.remote.webdriver import WebDriver

from scrapelab.core.limits import (
    DRIVER_COMMAND_TIMEOUT_SECONDS,
    PAGE_LOAD_TIMEOUT_SECONDS,
    PREVIEW_WINDOW_HEIGHT,
    PREVIEW_WINDOW_WIDTH,
    USER_AGENT,
)
from scrapelab.core.sources.browser_profile import BrowserProfile
from scrapelab.core.sources.chrome_driver_factory import (
    HEADLESS_ARGUMENT,
    PROFILE_ARGUMENT,
    TIMEOUTS_MILLISECONDS,
    ChromeDriverFactory,
)
from scrapelab.core.sources.driver_factory import DriverFactory
from scrapelab.core.sources.guarded_chrome import GuardedChrome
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

    def test_hides_the_window_by_default(self, tmp_path: Path) -> None:
        """A factory made without arguments starts Chrome headless."""
        factory = ChromeDriverFactory()
        assert factory.show_window is False
        assert HEADLESS_ARGUMENT in factory.options(BrowserProfile(tmp_path)).arguments

    def test_visible_factory_starts_without_headless(self, tmp_path: Path) -> None:
        """With ``show_window=True`` the start-up arguments hold no headless switch."""
        factory = ChromeDriverFactory(show_window=True)
        assert factory.show_window is True
        arguments = factory.options(BrowserProfile(tmp_path)).arguments
        assert not any("--headless" in argument for argument in arguments)

    @pytest.mark.parametrize("show_window", [False, True], ids=["hidden", "visible"])
    def test_starts_chrome_on_the_given_profile_folder(
        self, show_window: bool, tmp_path: Path
    ) -> None:
        """Chrome is told to keep its session in the profile folder the application made."""
        profile = BrowserProfile(tmp_path)
        options = ChromeDriverFactory(show_window=show_window).options(profile)
        assert f"{PROFILE_ARGUMENT}{profile.folder}" in options.arguments
        assert profile.folder.is_dir()
        assert profile.folder.parent == tmp_path

    @pytest.mark.parametrize("show_window", [False, True], ids=["hidden", "visible"])
    def test_both_modes_share_size_user_agent_and_load_strategy(
        self, show_window: bool, tmp_path: Path
    ) -> None:
        """Window size, user agent, page-load strategy and timeouts do not depend on the mode."""
        options = ChromeDriverFactory(show_window=show_window).options(BrowserProfile(tmp_path))
        window_size = f"--window-size={PREVIEW_WINDOW_WIDTH},{PREVIEW_WINDOW_HEIGHT}"
        assert window_size in options.arguments
        assert f"--user-agent={USER_AGENT}" in options.arguments
        assert options.page_load_strategy == "none"
        assert options.timeouts == dict(TIMEOUTS_MILLISECONDS)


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

    def test_every_command_to_chromedriver_has_a_timeout(self, chrome: WebDriver) -> None:
        """The client waits at most ``DRIVER_COMMAND_TIMEOUT_SECONDS`` for chromedriver."""
        executor = chrome.command_executor
        assert isinstance(executor, RemoteConnection)
        assert executor.client_config.timeout == DRIVER_COMMAND_TIMEOUT_SECONDS == 15.0

    def test_every_command_is_sent_once(self, chrome: WebDriver) -> None:
        """Each command gets a new connection with ``urllib3`` retries turned off."""
        assert isinstance(chrome, GuardedChrome)
        executor = chrome.command_executor
        assert isinstance(executor, RemoteConnection)
        assert executor.client_config.keep_alive is False
        pool_arguments = executor.client_config.init_args_for_pool_manager
        assert pool_arguments == {"init_args_for_pool_manager": {"retries": False}}

    @pytest.mark.skipif(sys.platform != "win32", reason="console windows exist only on Windows")
    def test_chromedriver_opens_no_console_window_on_windows(self, chrome: WebDriver) -> None:
        """On Windows, chromedriver is started with ``CREATE_NO_WINDOW``."""
        assert isinstance(chrome, Chrome)
        no_window = subprocess.CREATE_NO_WINDOW
        assert chrome.service.creation_flags & no_window == no_window

    def test_screenshot_is_a_png(self, chrome: WebDriver) -> None:
        """A screenshot of the started browser is PNG data."""
        assert chrome.get_screenshot_as_png().startswith(PNG_SIGNATURE)
