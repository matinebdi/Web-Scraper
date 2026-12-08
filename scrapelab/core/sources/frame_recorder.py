from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Final

from selenium.common.exceptions import WebDriverException
from urllib3.exceptions import HTTPError

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.errors import BrowserError, RunCancelledError, UrlNotAllowedError
from scrapelab.core.limits import (
    MAX_HIGHLIGHTED_ELEMENTS,
    MAX_SCREENSHOT_BYTES,
    MAX_SCROLL_STEPS,
    PREVIEW_WINDOW_HEIGHT,
    SCROLL_PAUSE_SECONDS,
)
from scrapelab.core.models import FrameStage, LogEntry, LogLevel, PreviewFrame
from scrapelab.core.policy.url_policy import UrlPolicy

if TYPE_CHECKING:
    from selenium.webdriver.remote.webdriver import WebDriver

CONNECTION_ERRORS: Final[tuple[type[Exception], ...]] = (HTTPError, OSError)
# The browser's own empty pages, such as about:blank before the first navigation: they
# show nothing of any site, so a picture of them is harmless.
BROWSER_PAGE_PREFIX: Final[str] = "about:"
OUTLINE_STYLE: Final[str] = "3px solid #0b6e63"
SCROLL_SCRIPT: Final[str] = "window.scrollBy(0, arguments[0]);"
AT_BOTTOM_SCRIPT: Final[str] = (
    "return Math.ceil(window.scrollY + window.innerHeight)"
    " >= document.documentElement.scrollHeight;"
)
OUTLINE_SCRIPT: Final[str] = """
const selectors = arguments[0];
const limit = arguments[1];
const outline = arguments[2];
const saved = [];
const invalid = [];
const seen = new Set();
window[Symbol.for("scrapelab.outline")] = saved;
window.scrollTo(0, 0);
for (const selector of selectors) {
  let matches = [];
  try {
    matches = document.querySelectorAll(selector);
  } catch (error) {
    invalid.push(selector);
  }
  for (const element of matches) {
    if (seen.size >= limit) {
      break;
    }
    if (!seen.has(element)) {
      seen.add(element);
      const original = element.getAttribute("style");
      saved.push([element, original]);
      const kept = original === null ? "" : original + ";";
      element.setAttribute("style", kept + "outline:" + outline + " !important");
    }
  }
}
return {"count": saved.length, "invalid": invalid};
"""
REMOVE_OUTLINE_SCRIPT: Final[str] = """
const key = Symbol.for("scrapelab.outline");
const saved = window[key] || [];
delete window[key];
for (const [element, original] of saved) {
  if (original === null) {
    element.removeAttribute("style");
  } else {
    element.setAttribute("style", original);
  }
}
"""


class FrameRecorder:
    """Takes pictures of the hidden browser and reports each one at once.

    Every picture goes to ``CrawlObserver.frame_captured`` the moment it is taken, which is
    what makes the preview live. Pictures are a courtesy: one the browser refuses, or one
    larger than ``MAX_SCREENSHOT_BYTES``, is skipped with a warning in the activity log and
    never ends the run. A lost or silent connection to chromedriver is different: it means
    the browser is gone, so it raises ``BrowserError`` (Selenium reports it with ``urllib3``
    errors or ``OSError``, not with its own exceptions).

    A command the browser does not answer, as when the page's JavaScript keeps Chrome busy,
    ends when chromedriver has not answered for ``DRIVER_COMMAND_TIMEOUT_SECONDS`` (set by
    ``ChromeDriverFactory``). After that the page is given up: no further command is sent,
    not even the one that removes the outline. Whenever a command fails or times out after
    the run's stop request was raised, ``RunCancelledError`` is raised instead of
    ``BrowserError``, so a stopped run ends as cancelled. A Stop pressed while a command
    hangs is therefore answered within ``DRIVER_COMMAND_TIMEOUT_SECONDS`` at worst.

    No picture of another site is ever taken. Before each picture the recorder asks the
    browser for the address it shows (one more command, through the same driver and
    under the same timeouts) and takes the picture only when the run's ``UrlPolicy``
    accepts that address, or when it is one of the browser's own empty pages
    (``about:blank`` and the like). A page that leaves the site while it loads or is
    scanned, also because the user clicked a link in a visible Chrome window, gets no
    picture from then on, and ``scan()`` stops at once, sending no further command; the
    page source's own check of the address then refuses the page. The address can still
    change between the check and the picture, in the moment between two commands.

    The outline drawn for the ``MATCHED`` picture is cosmetic. It is written into each
    element's ``style`` attribute and removed again before ``scan()`` returns by putting the
    attribute back exactly as it was (or removing it), so HTML read after ``scan()`` carries
    no trace of it. Working on the attribute, not on ``element.style``, matters: Chrome
    writes ``element.style`` changes back to the attribute lazily and would otherwise leave
    an empty ``style=""`` behind. When ``scan()`` raises, the page is abandoned and its HTML
    is never read, so the outline is not removed then.
    """

    def __init__(
        self, observer: CrawlObserver, highlight_selectors: tuple[str, ...], policy: UrlPolicy
    ) -> None:
        """Create a recorder for one run.

        Args:
            observer: Receives every picture and every warning.
            highlight_selectors: CSS selectors of the elements to outline in the ``MATCHED``
                picture, such as the item selector of the job; may be empty. They are handed
                to the browser as data, never written into a script. A selector the browser
                does not accept is skipped with a warning when a page is scanned.
            policy: The run's address policy; a picture is taken only while the browser
                shows an address it accepts.

        Raises:
            ValueError: If a selector is blank.
        """
        if any(not selector.strip() for selector in highlight_selectors):
            raise ValueError(f"highlight selectors must not be blank, got {highlight_selectors}")
        self._observer: Final[CrawlObserver] = observer
        self._highlight_selectors: Final[tuple[str, ...]] = highlight_selectors
        self._policy: Final[UrlPolicy] = policy

    def capture(
        self,
        driver: WebDriver,
        page_url: str,
        page_number: int,
        stage: FrameStage,
        cancel: CancelFlag,
    ) -> None:
        """Take one picture of the browser window and report it at once.

        A picture the browser cannot take, or one larger than ``MAX_SCREENSHOT_BYTES``, is
        skipped with a warning to the observer instead of raising. No picture is taken
        while the browser shows an address the policy refuses. Pictures taken here
        outline nothing, so their ``matched_count`` is 0 at every stage.

        Args:
            driver: The browser to take the picture of.
            page_url: Address of the page shown, for the frame's label.
            page_number: Position of the page in the run, starting at 1.
            stage: The moment the picture is taken.
            cancel: The run's stop request, looked at when chromedriver does not answer.

        Raises:
            ValueError: If ``page_number`` is below 1.
            RunCancelledError: If chromedriver cannot be reached or does not answer in time
                and the run has been stopped.
            BrowserError: If the browser cannot report the address it shows, or
                chromedriver cannot be reached or does not answer in time.
        """
        self._check_page_number(page_number)
        self._capture(driver, page_url, page_number, stage, 0, cancel)

    def scan(
        self, driver: WebDriver, page_url: str, page_number: int, cancel: CancelFlag
    ) -> None:
        """Scroll through a loaded page, then outline the matched elements, reporting pictures.

        The page is scrolled down one window height (``PREVIEW_WINDOW_HEIGHT``) at a time,
        at most ``MAX_SCROLL_STEPS`` times, pausing ``SCROLL_PAUSE_SECONDS`` after each step
        so lazy content can appear, and a ``SCROLLING`` picture is reported at each step. It
        stops early at the bottom; a page longer than the steps allow is noted in the log.
        A stop request ends the pause at once and the scan with it. Then the page is
        scrolled back to the top, at most ``MAX_HIGHLIGHTED_ELEMENTS`` elements matching the
        highlight selectors are outlined, one ``MATCHED`` picture is reported with the number
        outlined, and the outline is removed again.

        Once the browser shows an address the policy refuses, the scan ends at once: no
        picture of it is taken and no further command is sent, not even the one that
        removes the outline. A command chromedriver does not answer ends the scan after
        ``DRIVER_COMMAND_TIMEOUT_SECONDS``, and no further command is sent.

        Args:
            driver: The browser showing the loaded page.
            page_url: Address of the page shown, for the frames' labels.
            page_number: Position of the page in the run, starting at 1.
            cancel: The run's stop request, checked during every pause and looked at when a
                command fails.

        Raises:
            ValueError: If ``page_number`` is below 1.
            RunCancelledError: If the run is stopped while the page is scrolled, or a
                command fails or times out after the run was stopped.
            BrowserError: If the browser cannot be scrolled, gives an unexpected answer, the
                outline cannot be removed again, or chromedriver cannot be reached or does
                not answer in time.
        """
        self._check_page_number(page_number)
        if not self._scroll_down(driver, page_url, page_number, cancel):
            return
        outlined = self._outline(driver, page_number, cancel)
        stage = FrameStage.MATCHED
        if self._capture(driver, page_url, page_number, stage, outlined, cancel):
            self._run(driver, cancel, REMOVE_OUTLINE_SCRIPT)

    def _scroll_down(
        self, driver: WebDriver, page_url: str, page_number: int, cancel: CancelFlag
    ) -> bool:
        """Scroll down in bounded steps, reporting a ``SCROLLING`` picture at each one.

        Returns:
            False as soon as the browser shows an address the policy refuses, which ends
            the scan; True otherwise.

        Raises:
            RunCancelledError: If the run is stopped during a pause, or a command fails or
                times out after the run was stopped.
            BrowserError: If the browser cannot be scrolled or measured.
        """
        for _ in range(MAX_SCROLL_STEPS):
            self._run(driver, cancel, SCROLL_SCRIPT, PREVIEW_WINDOW_HEIGHT)
            if cancel.wait(SCROLL_PAUSE_SECONDS):
                raise RunCancelledError(f"stopped while page {page_number} was scrolled")
            if not self._capture(driver, page_url, page_number, FrameStage.SCROLLING, 0, cancel):
                return False
            at_bottom = self._run(driver, cancel, AT_BOTTOM_SCRIPT)
            if not isinstance(at_bottom, bool):
                raise BrowserError(f"unexpected answer while scrolling page {page_number}")
            if at_bottom:
                return True
        message = f"Page {page_number} is longer than {MAX_SCROLL_STEPS} window heights; "
        self._log(LogLevel.INFO, message + "the rest was not scrolled into view.")
        return True

    def _outline(self, driver: WebDriver, page_number: int, cancel: CancelFlag) -> int:
        """Scroll to the top and outline the matched elements.

        Returns:
            Number of elements outlined, at most ``MAX_HIGHLIGHTED_ELEMENTS``; 0 when the
            browser could not outline them, which is logged.

        Raises:
            RunCancelledError: If chromedriver cannot be reached or does not answer in time
                and the run has been stopped.
            BrowserError: If the browser answers with something other than a count, or
                chromedriver cannot be reached or does not answer in time.
        """
        selectors = list(self._highlight_selectors)
        try:
            answer = driver.execute_script(
                OUTLINE_SCRIPT, selectors, MAX_HIGHLIGHTED_ELEMENTS, OUTLINE_STYLE
            )
        except WebDriverException as error:
            message = f"Could not outline the matches on page {page_number}: {error.msg}"
            self._log(LogLevel.WARNING, message)
            return 0
        except CONNECTION_ERRORS as error:
            raise self._lost(error, page_number, cancel) from error
        if not isinstance(answer, dict):
            raise BrowserError(f"unexpected answer while outlining page {page_number}")
        count = answer.get("count")
        invalid = answer.get("invalid")
        if not isinstance(count, int) or not isinstance(invalid, list):
            raise BrowserError(f"unexpected answer while outlining page {page_number}")
        for selector in invalid:
            self._log(LogLevel.WARNING, f"Selector {selector!r} is not valid CSS; not outlined.")
        return count

    def _capture(
        self,
        driver: WebDriver,
        page_url: str,
        page_number: int,
        stage: FrameStage,
        matched_count: int,
        cancel: CancelFlag,
    ) -> bool:
        """Take one picture and report it, or log why it was skipped.

        Returns:
            False when the browser shows an address the policy refuses, and no picture
            was taken; True otherwise, also when the picture was skipped for another
            reason.

        Raises:
            RunCancelledError: If chromedriver cannot be reached or does not answer in time,
                or the browser cannot report its address, and the run has been stopped.
            BrowserError: If the browser cannot report its address, or chromedriver cannot
                be reached or does not answer in time.
        """
        if not self._shows_allowed_address(driver, page_number, cancel):
            return False
        try:
            png = driver.get_screenshot_as_png()
        except WebDriverException as error:
            self._log(LogLevel.WARNING, f"No preview picture of page {page_number}: {error.msg}")
            return True
        except CONNECTION_ERRORS as error:
            raise self._lost(error, page_number, cancel) from error
        if not png:
            self._log(LogLevel.WARNING, f"Chrome sent an empty picture of page {page_number}.")
            return True
        if len(png) > MAX_SCREENSHOT_BYTES:
            message = f"Preview picture of page {page_number} skipped: {len(png)} bytes is over"
            self._log(LogLevel.WARNING, f"{message} the {MAX_SCREENSHOT_BYTES}-byte limit.")
            return True
        frame = PreviewFrame(page_url, page_number, stage, png, matched_count)
        self._observer.frame_captured(frame)
        return True

    def _shows_allowed_address(
        self, driver: WebDriver, page_number: int, cancel: CancelFlag
    ) -> bool:
        """Whether the browser shows an address a picture may be taken of.

        Returns:
            True for an address the policy accepts and for the browser's own empty pages
            (``about:blank`` and the like); False for every other address.

        Raises:
            RunCancelledError: If the address cannot be read and the run has been stopped.
            BrowserError: If the browser cannot report its address, or chromedriver cannot
                be reached or does not answer in time.
        """
        try:
            current = driver.current_url
        except WebDriverException as error:
            if cancel.is_cancelled:
                raise RunCancelledError(f"stopped while previewing page {page_number}") from error
            message = f"Chrome did not tell which address page {page_number} shows: {error.msg}"
            raise BrowserError(message) from error
        except CONNECTION_ERRORS as error:
            raise self._lost(error, page_number, cancel) from error
        if current.startswith(BROWSER_PAGE_PREFIX):
            return True
        try:
            self._policy.check(current)
        except UrlNotAllowedError:
            return False
        return True

    def _run(self, driver: WebDriver, cancel: CancelFlag, script: str, *args: object) -> object:
        """Run one fixed script in the page.

        Raises:
            RunCancelledError: If the script fails or chromedriver does not answer, and the
                run has been stopped.
            BrowserError: If the browser fails to run it, or chromedriver cannot be reached
                or does not answer in time.
        """
        try:
            return driver.execute_script(script, *args)
        except WebDriverException as error:
            if cancel.is_cancelled:
                message = f"stopped while a preview script ran: {error.msg}"
                raise RunCancelledError(message) from error
            raise BrowserError(f"Chrome could not run the preview script: {error.msg}") from error
        except CONNECTION_ERRORS as error:
            if cancel.is_cancelled:
                message = f"stopped while chromedriver did not answer the preview script: {error}"
                raise RunCancelledError(message) from error
            message = f"chromedriver did not answer the preview script: {error}"
            raise BrowserError(message) from error

    def _lost(
        self, error: Exception, page_number: int, cancel: CancelFlag
    ) -> BrowserError | RunCancelledError:
        """Word the error for a connection to chromedriver that failed or timed out.

        It is ``RunCancelledError`` when the run has been stopped, so a Stop pressed while
        chromedriver did not answer still ends the run as cancelled.
        """
        message = f"chromedriver did not answer while previewing page {page_number}"
        if cancel.is_cancelled:
            return RunCancelledError(f"stopped while {message}: {error}")
        return BrowserError(f"{message}: {error}")

    def _log(self, level: LogLevel, message: str) -> None:
        """Send one line to the activity log, stamped with the local time."""
        self._observer.log(LogEntry(datetime.now().astimezone(), level, message))

    def _check_page_number(self, page_number: int) -> None:
        """Reject a page number below 1.

        Raises:
            ValueError: If ``page_number`` is below 1.
        """
        if page_number < 1:
            raise ValueError(f"page_number starts at 1, got {page_number}")
