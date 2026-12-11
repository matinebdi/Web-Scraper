import logging
import subprocess
import sys
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from selenium.common.exceptions import WebDriverException
from selenium.webdriver import ChromeOptions
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.remote.remote_connection import RemoteConnection
from selenium.webdriver.remote.webdriver import WebDriver
from urllib3.exceptions import HTTPError

from scrapelab.core.errors import BrowserError
from scrapelab.core.limits import (
    DRIVER_COMMAND_TIMEOUT_SECONDS,
    PAGE_LOAD_TIMEOUT_SECONDS,
    PREVIEW_WINDOW_HEIGHT,
    PREVIEW_WINDOW_WIDTH,
    USER_AGENT,
)
from scrapelab.core.sources.browser_profile import BrowserProfile
from scrapelab.core.sources.driver_factory import DriverFactory
from scrapelab.core.sources.guarded_chrome import GuardedChrome

DRIVER_ERRORS: Final[tuple[type[Exception], ...]] = (WebDriverException, HTTPError, OSError)
MILLISECONDS_PER_SECOND: Final[int] = 1_000
POOL_MANAGER_ARGS_KEY: Final[str] = "init_args_for_pool_manager"
RETRIES_ARGUMENT: Final[str] = "retries"
COMMAND_RETRIES: Final[bool] = False
PAGE_LOAD_STRATEGY: Final[str] = "none"
HEADLESS_ARGUMENT: Final[str] = "--headless=new"
PROFILE_ARGUMENT: Final[str] = "--user-data-dir="
CHROME_ARGUMENTS: Final[tuple[str, ...]] = (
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
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class ChromeDriverFactory(DriverFactory):
    """Starts Chrome for one run, set to hand control back while a page loads.

    Chrome is hidden (started with ``HEADLESS_ARGUMENT``) unless the factory was made with
    ``show_window=True``; then its window is on the screen, where the user can watch it
    work. Nothing else differs between the two.

    The window is ``PREVIEW_WINDOW_WIDTH`` by ``PREVIEW_WINDOW_HEIGHT`` and so is the visible
    page area, so every preview picture and every scroll step has that size. Requests carry
    ``USER_AGENT``. With the page-load strategy ``"none"``, ``driver.get()`` returns at once,
    which lets the caller take pictures while the page is still loading; page loads and
    scripts are bounded by ``PAGE_LOAD_TIMEOUT_SECONDS``.

    Every later command to chromedriver waits at most ``DRIVER_COMMAND_TIMEOUT_SECONDS`` for
    its answer and is sent once: the connection to chromedriver is opened anew for each
    command (Selenium's ``keep_alive=False``) with ``urllib3`` retries turned off, set
    through Selenium's ``ClientConfig`` (``init_args_for_pool_manager``). Without that,
    ``urllib3`` sends a timed-out ``GET`` such as a screenshot up to three times more, so one
    command could take four times the limit. A command that gets no answer in time makes the
    browser given up (see ``GuardedChrome``), which ends the run with ``BrowserError``
    instead of hanging it, and its ``quit()`` then ends Chrome's processes too. The very
    first command, which opens the browser session inside ``create()``, is still bounded by
    Selenium's own default for Chrome (120 s in Selenium 4.54), since Selenium offers no
    supported way to change it for ``Chrome``.

    Each browser runs on its own ``BrowserProfile``, a folder the factory makes in the
    system's temporary folder and names with ``PROFILE_ARGUMENT``; ``GuardedChrome.quit()``
    removes it, and ``create()`` removes it itself when Chrome cannot be started. Nothing
    of a session, signed in or not, is kept after a run.

    On Windows, chromedriver (a console program) is started with
    ``subprocess.CREATE_NO_WINDOW``, so a windowed build of the application without a
    console never flashes a black console window. Other platforms start it unchanged.

    Creating the factory starts and downloads nothing; Chrome is started, and chromedriver
    located by Selenium Manager, only when ``create()`` is called.

    Attributes:
        show_window: Whether Chrome's window is on the screen instead of hidden.
    """

    def __init__(self, show_window: bool = False) -> None:
        """Create a factory; nothing is started yet.

        Args:
            show_window: ``True`` to show Chrome's window on the screen, ``False`` to run it
                hidden (headless).
        """
        self._show_window: Final[bool] = show_window

    @property
    def show_window(self) -> bool:
        """Whether Chrome's window is on the screen instead of hidden."""
        return self._show_window

    def create(self) -> WebDriver:
        """Start Chrome, hidden or with its window on the screen.

        The caller owns the browser and must call its ``quit()`` when done.

        Returns:
            A running ``GuardedChrome``, ready to load pages.

        Raises:
            BrowserError: If Chrome or chromedriver cannot be found, started or reached, the
                browser refuses the command timeout or the preview window size, or its
                profile folder cannot be made.
        """
        try:
            profile = BrowserProfile()
        except OSError as error:
            raise BrowserError(f"Chrome's profile folder could not be made: {error}") from error
        try:
            driver = GuardedChrome(self.options(profile), self._service(), profile)
        except WebDriverException as error:
            profile.remove()
            raise BrowserError(f"Chrome could not be started: {error.msg}") from error
        except (HTTPError, OSError) as error:
            profile.remove()
            raise BrowserError(f"chromedriver could not be run or reached: {error}") from error
        try:
            self._configure(driver)
        except BrowserError:
            self._quit_quietly(driver)
            raise
        return driver

    def _configure(self, driver: GuardedChrome) -> None:
        """Bound every further command to chromedriver and send it once; set the page area.

        Raises:
            BrowserError: If the driver has no connection whose timeout can be set, or the
                browser refuses the preview window size or cannot be reached.
        """
        executor = driver.command_executor
        if not isinstance(executor, RemoteConnection):
            raise BrowserError("Chrome started without a connection to chromedriver")
        executor.client_config.timeout = DRIVER_COMMAND_TIMEOUT_SECONDS
        executor.client_config.init_args_for_pool_manager = {
            POOL_MANAGER_ARGS_KEY: {RETRIES_ARGUMENT: COMMAND_RETRIES}
        }
        try:
            driver.execute_cdp_cmd(VIEWPORT_COMMAND, dict(VIEWPORT_METRICS))
        except DRIVER_ERRORS as error:
            message = f"Chrome refused the preview window size: {error}"
            raise BrowserError(message) from error

    def _quit_quietly(self, driver: GuardedChrome) -> None:
        """Quit a browser that could not be set up; a failure is only logged with ``logging``."""
        try:
            driver.quit()
        except DRIVER_ERRORS as error:
            LOGGER.warning("Chrome did not quit cleanly after a failed start: %s", error)

    def _service(self) -> Service:
        """Build the chromedriver service, without a console window on Windows."""
        service = Service()
        if sys.platform == "win32":
            service.creation_flags = subprocess.CREATE_NO_WINDOW
        return service

    def options(self, profile: BrowserProfile) -> ChromeOptions:
        """Build the start-up options ``create()`` gives Chrome; nothing is started.

        Args:
            profile: The folder the browser is to keep its session in.

        Returns:
            New options holding ``HEADLESS_ARGUMENT`` unless the window is shown, then
            ``CHROME_ARGUMENTS`` (window size, user agent), ``PROFILE_ARGUMENT`` with the
            profile's folder, ``PAGE_LOAD_STRATEGY`` and ``TIMEOUTS_MILLISECONDS``.
        """
        options = ChromeOptions()
        if not self._show_window:
            options.add_argument(HEADLESS_ARGUMENT)
        for argument in CHROME_ARGUMENTS:
            options.add_argument(argument)
        options.add_argument(f"{PROFILE_ARGUMENT}{profile.folder}")
        options.page_load_strategy = PAGE_LOAD_STRATEGY
        options.timeouts = dict(TIMEOUTS_MILLISECONDS)
        return options
