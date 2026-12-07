import socket
import time
from collections.abc import Iterator
from typing import Final

import pytest
from selenium.webdriver import Chrome
from selenium.webdriver.remote.remote_connection import RemoteConnection
from urllib3.exceptions import HTTPError

from scrapelab.core.sources.chrome_driver_factory import ChromeDriverFactory
from scrapelab.core.sources.guarded_chrome import GuardedChrome
from tests.support.sample_site import SampleSite

TINY_TIMEOUT_SECONDS: Final[float] = 0.001
PROMPT_SECONDS: Final[float] = 3.0
REFUSAL_SECONDS: Final[float] = 0.5
TITLE_SCRIPT: Final[str] = "return document.title;"


@pytest.fixture
def chrome() -> Iterator[GuardedChrome]:
    """Start one headless Chrome for one test and quit it afterwards.

    Yields:
        The running browser; quitting it again after the test changes nothing.
    """
    driver = ChromeDriverFactory().create()
    assert isinstance(driver, GuardedChrome)
    try:
        yield driver
    finally:
        driver.quit()


@pytest.mark.browser
class TestGuardedChrome:
    """Checks how a real headless Chrome is given up and ended."""

    def test_is_a_chrome_that_starts_not_given_up(self, chrome: GuardedChrome) -> None:
        """A new browser is Selenium's ``Chrome`` and answers commands."""
        assert isinstance(chrome, Chrome)
        assert not chrome.is_given_up
        assert chrome.execute_script("return 1 + 1;") == 2

    def test_normal_quit_ends_chromedriver_and_chrome(self, chrome: GuardedChrome) -> None:
        """Quitting a browser that answers ends chromedriver and Chrome."""
        address = self._debugger_address(chrome)
        chrome.quit()
        self._assert_ended(chrome, address)
        assert not chrome.is_given_up

    def test_unanswered_command_gives_the_browser_up(
        self, chrome: GuardedChrome, sample_site: SampleSite
    ) -> None:
        """After one command without an answer, later ones are refused at once."""
        chrome.get(sample_site.url("/index.html"))
        executor = chrome.command_executor
        assert isinstance(executor, RemoteConnection)
        executor.client_config.timeout = TINY_TIMEOUT_SECONDS
        with pytest.raises(HTTPError):
            chrome.get_screenshot_as_png()
        assert chrome.is_given_up
        began = time.monotonic()
        with pytest.raises(ConnectionAbortedError, match="not sent"):
            chrome.execute_script(TITLE_SCRIPT)
        assert time.monotonic() - began < REFUSAL_SECONDS

    def test_quit_of_a_given_up_browser_ends_its_processes(
        self, chrome: GuardedChrome, sample_site: SampleSite
    ) -> None:
        """``quit()`` ends chromedriver and Chrome without waiting for the session to end."""
        chrome.get(sample_site.url("/index.html"))
        address = self._debugger_address(chrome)
        executor = chrome.command_executor
        assert isinstance(executor, RemoteConnection)
        executor.client_config.timeout = TINY_TIMEOUT_SECONDS
        with pytest.raises(HTTPError):
            chrome.get_screenshot_as_png()
        began = time.monotonic()
        chrome.quit()
        assert time.monotonic() - began < PROMPT_SECONDS
        self._assert_ended(chrome, address)

    def _debugger_address(self, chrome: GuardedChrome) -> tuple[str, int]:
        """The host and port Chrome listens on for chromedriver's commands."""
        address = str(chrome.capabilities["goog:chromeOptions"]["debuggerAddress"])
        host, _, port = address.rpartition(":")
        return host, int(port)

    def _assert_ended(self, chrome: GuardedChrome, address: tuple[str, int]) -> None:
        """Check that chromedriver has exited and Chrome no longer listens."""
        process = chrome.service.process
        assert process is not None
        assert process.poll() is not None
        with pytest.raises(OSError):
            socket.create_connection(address, timeout=PROMPT_SECONDS).close()
