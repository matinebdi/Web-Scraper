import logging
import os
import subprocess
import sys
from collections.abc import Generator
from pathlib import Path
from typing import Any, Final

from selenium.webdriver import Chrome, ChromeOptions
from selenium.webdriver.chrome.service import Service
from urllib3.exceptions import HTTPError

from scrapelab.core.sources.browser_profile import BrowserProfile

CONNECTION_ERRORS: Final[tuple[type[Exception], ...]] = (HTTPError, OSError)
SYSTEM_ROOT_VARIABLE: Final[str] = "SystemRoot"
DEFAULT_SYSTEM_ROOT: Final[str] = "C:\\Windows"
TASKKILL_PATH: Final[tuple[str, ...]] = ("System32", "taskkill.exe")
TASKKILL_OPTIONS: Final[tuple[str, ...]] = ("/F", "/T", "/PID")
TASKKILL_TIMEOUT_SECONDS: Final[float] = 10.0
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class GuardedChrome(Chrome):
    """Chrome that gives up a browser chromedriver stopped answering, and leaves nothing behind.

    It is Selenium's ``Chrome`` with two guards. First, once one command has failed to reach
    chromedriver or has had no answer in time (``urllib3`` errors and ``OSError``, as when
    the page's JavaScript keeps Chrome busy), the browser is given up: every later command,
    ``quit()``'s own included, raises ``ConnectionAbortedError`` at once instead of being
    sent and waited for again. Second, ``quit()`` of a browser given up ends chromedriver
    together with every process it started, so a hung Chrome is not left running. That
    matters because chromedriver cannot close a Chrome whose page is busy: it is still
    waiting for the page itself, and stopping only chromedriver leaves Chrome behind.

    Ending the process tree uses Windows' ``taskkill /F /T``, from the ``System32`` folder
    named by the ``SystemRoot`` environment variable. On other platforms only chromedriver
    is stopped, as Selenium does, and a hung Chrome may be left running there. A tree that
    cannot be ended is a warning in Python's ``logging``; ``quit()`` still never raises more
    than Selenium's own ``quit()`` does.

    The browser runs on a ``BrowserProfile`` the application made for it, and ``quit()``
    removes that folder at its end, after the processes have ended, whether the browser
    closed by itself or was given up, so nothing of the session is kept.

    Attributes:
        is_given_up: Whether a command failed to reach chromedriver or was not answered in
            time, so no further command is sent.
    """

    def __init__(self, options: ChromeOptions, service: Service, profile: BrowserProfile) -> None:
        """Start chromedriver and Chrome, with a new connection for every command.

        A connection per command (``keep_alive=False``) is what lets
        ``ChromeDriverFactory`` change how the connection behaves after start-up. When
        starting fails, the caller still owns the profile and removes it.

        Args:
            options: The browser's start-up options, which name the profile's folder.
            service: The chromedriver service to start.
            profile: The folder the browser keeps its session in; removed by ``quit()``.

        Raises:
            WebDriverException: If Chrome or chromedriver cannot be found or started.
            OSError: If chromedriver cannot be run.
        """
        self._is_given_up = False
        self._profile: Final[BrowserProfile] = profile
        super().__init__(options=options, service=service, keep_alive=False)

    @property
    def is_given_up(self) -> bool:
        """Whether a command failed to reach chromedriver or was not answered in time."""
        return self._is_given_up

    def execute(
        self,
        driver_command: str | Generator[dict[str, Any], Any, Any],
        params: dict[str, Any] | None = None,
    ) -> Any:
        """Send one command, unless the browser has been given up.

        Args:
            driver_command: The name of the WebDriver command, or a BiDi command.
            params: The command's parameters.

        Returns:
            chromedriver's answer, as Selenium's ``execute()`` returns it.

        Raises:
            ConnectionAbortedError: If an earlier command was not answered, so this one is
                not sent.
            HTTPError: If chromedriver cannot be reached or does not answer in time; the
                browser is given up from then on.
            OSError: If the connection to chromedriver fails; the browser is given up.
            WebDriverException: If chromedriver answers with an error.
        """
        if self._is_given_up:
            message = "chromedriver stopped answering earlier, so the command was not sent"
            raise ConnectionAbortedError(f"{message}: {driver_command!r}")
        try:
            return super().execute(driver_command, params)
        except CONNECTION_ERRORS:
            self._is_given_up = True
            raise

    def quit(self) -> None:
        """Quit the browser and chromedriver, then remove the browser's profile folder.

        The folder is removed also when quitting fails; a folder that cannot be removed is
        logged by ``BrowserProfile``.

        Raises:
            ConnectionAbortedError: As Selenium's ``quit()`` may for a given-up browser.
        """
        try:
            super().quit()
        finally:
            self._profile.remove()

    def stop_client(self) -> None:
        """End chromedriver's whole process tree if the browser was given up.

        Selenium calls this hook inside ``quit()``, after the session was ended or failed
        to end and before chromedriver itself is stopped, which is the last moment the
        tree of processes chromedriver started can still be found from it.
        """
        if not self._is_given_up:
            return
        process = self.service.process
        if process is None or process.poll() is not None:
            return
        if sys.platform == "win32":
            self._end_tree_on_windows(process)

    def _end_tree_on_windows(self, process: subprocess.Popen[bytes]) -> None:
        """End chromedriver and every process it started, and wait until it has exited.

        Waiting matters: Selenium then sees chromedriver gone and does not ask it to shut
        down, which against a closed port costs seconds on Windows. A failure is logged.
        """
        system_root = Path(os.environ.get(SYSTEM_ROOT_VARIABLE, DEFAULT_SYSTEM_ROOT))
        taskkill = str(system_root.joinpath(*TASKKILL_PATH))
        command = [taskkill, *TASKKILL_OPTIONS, str(process.pid)]
        try:
            finished = subprocess.run(
                command,
                capture_output=True,
                timeout=TASKKILL_TIMEOUT_SECONDS,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except (OSError, subprocess.SubprocessError) as error:
            LOGGER.warning("Chrome's processes could not be ended: %s", error)
            return
        if finished.returncode != 0:
            message = "Chrome's processes could not all be ended (taskkill exit code %d)"
            LOGGER.warning(message, finished.returncode)
            return
        try:
            process.wait(TASKKILL_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired as error:
            LOGGER.warning("chromedriver had not exited after being ended: %s", error)
