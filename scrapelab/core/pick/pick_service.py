from __future__ import annotations

import logging
import math
import time
from datetime import datetime
from typing import TYPE_CHECKING, Final

import requests

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.errors import (
    BrowserError,
    RobotsDisallowedError,
    RunCancelledError,
    ScraperError,
)
from scrapelab.core.limits import PICK_POLL_SECONDS, PICK_TIMEOUT_SECONDS
from scrapelab.core.models import LogEntry, LogLevel, PickedPart
from scrapelab.core.pick.element_picker import (
    DRIVER_ERRORS,
    WINDOW_CLOSED_MESSAGE,
    WINDOW_GONE_ERRORS,
    ElementPicker,
)
from scrapelab.core.policy.robots_gate import RobotsGate
from scrapelab.core.policy.robots_rule_finder import RobotsRuleFinder
from scrapelab.core.policy.url_policy import UrlPolicy
from scrapelab.core.sources.browser_page_source import BrowserPageSource
from scrapelab.core.sources.driver_factory import DriverFactory
from scrapelab.core.sources.frame_recorder import FrameRecorder

if TYPE_CHECKING:
    from selenium.webdriver.remote.webdriver import WebDriver

# One look per PICK_POLL_SECONDS for the longest pick allowed, and one more at the end.
MAX_PICK_POLLS: Final[int] = math.ceil(PICK_TIMEOUT_SECONDS / PICK_POLL_SECONDS) + 1
SENTENCE_ENDINGS: Final[tuple[str, ...]] = (".", "!", "?")
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class PickService:
    """Lets the user pick a part of a page by clicking it in Chrome's own window.

    One pick runs from start to end in ``pick``. The address must pass a ``UrlPolicy`` and
    the site's robots.txt (a ``RobotsGate``, verdict reported through
    ``CrawlObserver.robots_checked``) before Chrome is started, so a refused address, or a
    site whose robots.txt cannot be read, is never loaded. Chrome then opens in its own
    window on a profile of its own (the factory's), and a ``BrowserPageSource`` loads the
    page with the checks a run makes: the address it ended on must pass the policy and,
    when it moved, robots.txt, and Chrome's error pages are refused. No preview picture
    is taken. An ``ElementPicker`` arms the page and is polled every ``PICK_POLL_SECONDS``,
    at most ``timeout_seconds`` long and ``MAX_PICK_POLLS`` times, until the user clicks a
    part, presses Stop or closes the window. Before each poll the address the browser
    shows is checked again with the policy and, when it is not the loaded one, robots.txt,
    so a part is never picked on a page the run could not read. Chrome is quit in every
    case. Nothing of the page is kept besides the picked selectors.

    ``pick`` never raises a ``ScraperError``. An error that is not a ``ScraperError`` is a
    programming error: it ends the pick and is written with its traceback to Python's
    ``logging`` (logger ``scrapelab.core.pick.pick_service``). The last log line of every
    pick says how it ended.

    Attributes:
        timeout_seconds: Longest one pick waits for the user's click, in seconds.
    """

    def __init__(
        self,
        session: requests.Session,
        driver_factory: DriverFactory,
        timeout_seconds: float = PICK_TIMEOUT_SECONDS,
    ) -> None:
        """Keep what a pick needs; nothing is requested or started yet.

        Args:
            session: HTTP session robots.txt is read with; owned by the caller.
            driver_factory: Starts Chrome for each pick; must show a window.
            timeout_seconds: Longest one pick waits for the user's click, from 0
                (excluded) to ``PICK_TIMEOUT_SECONDS``; tests pass a shorter one.

        Raises:
            ValueError: If the factory shows no window or the timeout is out of range.
        """
        if not driver_factory.show_window:
            raise ValueError("picking needs a Chrome window: the factory must show one")
        if not (math.isfinite(timeout_seconds) and 0 < timeout_seconds <= PICK_TIMEOUT_SECONDS):
            message = f"timeout_seconds must be in (0, {PICK_TIMEOUT_SECONDS}]"
            raise ValueError(f"{message}, got {timeout_seconds}")
        self._session: Final[requests.Session] = session
        self._driver_factory: Final[DriverFactory] = driver_factory
        self._timeout_seconds: Final[float] = timeout_seconds
        self._picker: Final[ElementPicker] = ElementPicker()

    @property
    def timeout_seconds(self) -> float:
        """Longest one pick waits for the user's click, in seconds."""
        return self._timeout_seconds

    def pick(self, url: str, observer: CrawlObserver, cancel: CancelFlag) -> PickedPart | None:
        """Open the page in Chrome's window and wait for the user to click a part of it.

        Args:
            url: Address of the page, as the user typed it.
            observer: Receives the robots.txt verdict and the log lines.
            cancel: The pick's stop request.

        Returns:
            The part the user clicked, or None when nothing was picked: the address was
            refused, the user pressed Stop or closed the window, the time ran out, or
            the browser failed. The last log line says which.
        """
        try:
            return self._pick(url, observer, cancel)
        except RobotsDisallowedError as error:
            observer.robots_checked(error.verdict)
            self._nothing(observer, LogLevel.ERROR, str(error))
        except RunCancelledError:
            self._nothing(observer, LogLevel.WARNING, "the pick was stopped")
        except BrowserError as error:
            closed = str(error) == WINDOW_CLOSED_MESSAGE
            self._nothing(observer, LogLevel.WARNING if closed else LogLevel.ERROR, str(error))
        except ScraperError as error:
            self._nothing(observer, LogLevel.ERROR, str(error))
        except Exception as error:
            LOGGER.exception("unexpected error while a part was picked", exc_info=error)
            reason = f"an unexpected error in the program ({type(error).__name__})"
            self._nothing(observer, LogLevel.ERROR, reason)
        return None

    def _pick(self, url: str, observer: CrawlObserver, cancel: CancelFlag) -> PickedPart | None:
        """Check the address, open Chrome on it and wait for the click.

        Returns:
            The part the user clicked, or None when the time ran out or Stop was pressed;
            both are logged here.

        Raises:
            ScraperError: If the address is refused, robots.txt cannot be read or refuses
                the page, Stop comes while the page loads, or Chrome fails.
        """
        policy = UrlPolicy(url)
        robots = RobotsGate(self._session, policy, RobotsRuleFinder(), cancel)
        verdict = robots.check(policy.start_url)
        observer.robots_checked(verdict)
        if not verdict.allowed:
            self._nothing(observer, LogLevel.ERROR, f"robots.txt does not allow {verdict.url}")
            return None
        recorder = FrameRecorder(observer, (), policy)
        source = BrowserPageSource(self._driver_factory, policy, robots, recorder, cancel)
        try:
            source.open()
            loaded = source.load(policy.start_url)
            driver = source.driver
            self._picker.arm(driver, loaded)
            message = f"Chrome is open on {loaded}: click the part of the page you want."
            self._log(observer, LogLevel.INFO, message)
            part = self._wait(driver, loaded, policy, robots, cancel)
        finally:
            source.close()
        if part is not None:
            parts = "1 part" if part.match_count == 1 else f"{part.match_count} parts"
            message = f"Picked {part.item_selector}: it matches {parts} of the page."
            self._log(observer, LogLevel.INFO, message)
        elif cancel.is_cancelled:
            self._nothing(observer, LogLevel.WARNING, "the pick was stopped")
        else:
            reason = f"no part was clicked within {self._timeout_seconds:g} seconds"
            self._nothing(observer, LogLevel.WARNING, reason)
        return part

    def _wait(
        self,
        driver: WebDriver,
        loaded: str,
        policy: UrlPolicy,
        robots: RobotsGate,
        cancel: CancelFlag,
    ) -> PickedPart | None:
        """Look for the user's click until it comes, Stop is pressed or the time is up.

        Returns:
            The part the user clicked, or None when the time ran out or Stop was pressed.

        Raises:
            UrlNotAllowedError: If the browser shows an address the policy refuses.
            RobotsDisallowedError: If it shows another page that robots.txt refuses.
            RobotsUnavailableError: If robots.txt has to be asked and cannot be read.
            BrowserError: If the window was closed or Chrome stopped answering.
        """
        deadline = time.monotonic() + self._timeout_seconds
        for _ in range(MAX_PICK_POLLS):
            shown = self._shown(driver, loaded, policy, robots)
            part = self._picker.poll(driver, shown)
            if part is not None:
                return part
            remaining = deadline - time.monotonic()
            if remaining <= 0 or cancel.wait(min(PICK_POLL_SECONDS, remaining)):
                return None
        return None

    def _shown(self, driver: WebDriver, loaded: str, policy: UrlPolicy, robots: RobotsGate) -> str:
        """The address the browser shows, once the policy and, if it moved, robots.txt allow it.

        Raises:
            UrlNotAllowedError: If the policy refuses the address.
            RobotsDisallowedError: If robots.txt refuses it.
            RobotsUnavailableError: If robots.txt has to be asked and cannot be read.
            BrowserError: If the window was closed or Chrome stopped answering.
        """
        try:
            current = driver.current_url
        except WINDOW_GONE_ERRORS as error:
            raise BrowserError(WINDOW_CLOSED_MESSAGE) from error
        except DRIVER_ERRORS as error:
            raise BrowserError(f"Chrome stopped answering while picking: {error}") from error
        shown = policy.check(current)
        if shown != loaded:
            verdict = robots.check(shown)
            if not verdict.allowed:
                raise RobotsDisallowedError(verdict)
        return shown

    def _nothing(self, observer: CrawlObserver, level: LogLevel, reason: str) -> None:
        """Log that nothing was picked, and why."""
        text = f"Nothing was picked: {reason}"
        self._log(observer, level, text if text.endswith(SENTENCE_ENDINGS) else f"{text}.")

    def _log(self, observer: CrawlObserver, level: LogLevel, message: str) -> None:
        """Send one line to the activity log, stamped with the local time."""
        observer.log(LogEntry(datetime.now().astimezone(), level, message))
