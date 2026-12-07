from typing import Final

from selenium.common.exceptions import TimeoutException
from selenium.webdriver.remote.webdriver import WebDriver

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.sources.browser_page_source import DOCUMENT_URL_SCRIPT, READY_STATE_SCRIPT
from scrapelab.core.sources.frame_recorder import AT_BOTTOM_SCRIPT, OUTLINE_SCRIPT

PNG_SIGNATURE: Final[bytes] = b"\x89PNG\r\n\x1a\n"
FAKE_PNG: Final[bytes] = PNG_SIGNATURE + b"fake picture"
FAKE_HTML: Final[str] = "<html><head></head><body></body></html>"
READY_STATE_SCRIPT_MARK: Final[str] = "document.readyState"
LOADING_STATE: Final[str] = "loading"
BLANK_ADDRESS: Final[str] = "about:blank"
MAX_RECORDED_CALLS: Final[int] = 10_000


class FakeWebDriver(WebDriver):
    """Stands in for a browser so tests can drive the browser code without Chrome.

    It answers what the page source and the recorder ask: navigation, the document's ready
    state and address, screenshots, the scroll and outline scripts of a page that fits in one
    window, the HTML and the script timeout. Tests can script a navigation Chrome has not
    committed yet (its ready-state reads time out), a page that stays loading for a number of
    steps (or for ever), an address that changes while the page loads, a connection to
    chromedriver that fails on every command, a screenshot that fails (also as a command
    chromedriver never answers, optionally with Stop pressed while it hangs), and a
    ``quit()`` that fails. Any other script answers ``None``. No connection is opened, so the
    base class is never initialised.

    Attributes:
        visited: Every address passed to ``get()``, oldest first.
        screenshot_count: How many screenshots were asked for.
        quit_count: How many times ``quit()`` was called.
        page_source_reads: How many times the HTML was read.
        ready_state_reads: How many times the ready state was read since the last ``get()``.
        script_timeouts: Every script timeout set, in seconds, oldest first.
        scripts_run: Every script passed to ``execute_script()``, oldest first.
    """

    def __init__(
        self,
        ready_state: str = "complete",
        screenshot: bytes = FAKE_PNG,
        screenshot_error: Exception | None = None,
        loading_steps: int = 0,
        uncommitted_steps: int = 0,
        addresses: tuple[str, ...] = (),
        command_error: Exception | None = None,
        quit_error: Exception | None = None,
        stop_on_screenshot: CancelFlag | None = None,
        error_after_stop: Exception | None = None,
    ) -> None:
        """Create a browser stand-in.

        Args:
            ready_state: What ``document.readyState`` answers once the loading steps are
                over; anything but ``"complete"`` makes a page that never finishes.
            screenshot: The picture every screenshot returns.
            screenshot_error: Raised by every screenshot instead, when given: a
                ``WebDriverException`` for a picture Chrome refuses, a ``urllib3`` error for a
                command chromedriver did not answer in time.
            loading_steps: How many ready-state reads after each ``get()`` answer
                ``"loading"`` before ``ready_state`` is answered; counted after the
                uncommitted steps.
            uncommitted_steps: How many ready-state reads after each ``get()`` raise
                ``TimeoutException``, as Chrome does while the server has not answered.
            addresses: The address the browser shows after the first, second, ... ready-state
                read of a page; the last one stays. Empty means the address given to
                ``get()``.
            command_error: Raised by every command except ``quit()`` when given, as a
                chromedriver that died raises ``urllib3`` errors or ``OSError``.
            quit_error: Raised by ``quit()`` after it is counted, when given.
            stop_on_screenshot: Raised (cancelled) at every screenshot before it answers or
                fails, as a Stop pressed while the command was in flight, when given.
            error_after_stop: Raised by every command except ``quit()`` once
                ``stop_on_screenshot`` has been raised, when both are given.

        Raises:
            ValueError: If ``loading_steps`` or ``uncommitted_steps`` is negative.
        """
        if min(loading_steps, uncommitted_steps) < 0:
            message = f"step counts must not be negative, got {loading_steps}, {uncommitted_steps}"
            raise ValueError(message)
        self._ready_state: Final[str] = ready_state
        self._screenshot: Final[bytes] = screenshot
        self._screenshot_error: Final[Exception | None] = screenshot_error
        self._loading_steps: Final[int] = loading_steps
        self._uncommitted_steps: Final[int] = uncommitted_steps
        self._addresses: Final[tuple[str, ...]] = addresses
        self._command_error: Final[Exception | None] = command_error
        self._quit_error: Final[Exception | None] = quit_error
        self._stop_on_screenshot: Final[CancelFlag | None] = stop_on_screenshot
        self._error_after_stop: Final[Exception | None] = error_after_stop
        self._scripts_run: Final[list[str]] = []
        self._visited: Final[list[str]] = []
        self._script_timeouts: Final[list[float]] = []
        self._screenshot_count = 0
        self._quit_count = 0
        self._page_source_reads = 0
        self._ready_state_reads = 0

    def __repr__(self) -> str:
        """Name the stand-in without touching the base class's session."""
        return f"FakeWebDriver(ready_state={self._ready_state!r})"

    @property
    def visited(self) -> tuple[str, ...]:
        """Every address passed to ``get()``, oldest first."""
        return tuple(self._visited)

    @property
    def screenshot_count(self) -> int:
        """How many screenshots were asked for."""
        return self._screenshot_count

    @property
    def quit_count(self) -> int:
        """How many times ``quit()`` was called."""
        return self._quit_count

    @property
    def page_source_reads(self) -> int:
        """How many times the HTML was read."""
        return self._page_source_reads

    @property
    def ready_state_reads(self) -> int:
        """How many times the ready state was read since the last ``get()``."""
        return self._ready_state_reads

    @property
    def script_timeouts(self) -> tuple[float, ...]:
        """Every script timeout set, in seconds, oldest first."""
        return tuple(self._script_timeouts)

    @property
    def scripts_run(self) -> tuple[str, ...]:
        """Every script passed to ``execute_script()``, oldest first."""
        return tuple(self._scripts_run)

    @property
    def current_url(self) -> str:
        """The scripted address for the current loading step, else the last ``get()``.

        Before the first ``get()`` it is ``about:blank``. Uncommitted steps do not count.
        """
        self._fail_if_asked()
        answered = self._ready_state_reads - self._uncommitted_steps
        if self._addresses and answered > 0:
            step = min(answered, len(self._addresses))
            return self._addresses[step - 1]
        return self._visited[-1] if self._visited else BLANK_ADDRESS

    @property
    def page_source(self) -> str:
        """A minimal empty document; every read is counted."""
        self._fail_if_asked()
        self._page_source_reads += 1
        return FAKE_HTML

    def get(self, url: str) -> None:
        """Record the address instead of loading it, and start counting loading steps anew.

        Args:
            url: The address to "load".

        Raises:
            OverflowError: If more than ``MAX_RECORDED_CALLS`` addresses were recorded.
        """
        self._fail_if_asked()
        if len(self._visited) >= MAX_RECORDED_CALLS:
            raise OverflowError(f"more than {MAX_RECORDED_CALLS} addresses recorded")
        self._visited.append(url)
        self._ready_state_reads = 0

    def execute_script(self, script: str, *args: object) -> object:
        """Answer the scripts the page source and the recorder run.

        Args:
            script: The JavaScript the caller would run.
            *args: Its arguments, ignored.

        Returns:
            The ready state for a script that reads it (``"loading"`` during the loading
            steps), the current address for the document-address script, True for the
            bottom-of-page script, an empty outline answer for the outline script, otherwise
            ``None``.

        Raises:
            OverflowError: If more than ``MAX_RECORDED_CALLS`` scripts were recorded.
        """
        self._fail_if_asked()
        if len(self._scripts_run) >= MAX_RECORDED_CALLS:
            raise OverflowError(f"more than {MAX_RECORDED_CALLS} scripts recorded")
        self._scripts_run.append(script)
        if script == READY_STATE_SCRIPT or READY_STATE_SCRIPT_MARK in script:
            return self._next_ready_state()
        if script == DOCUMENT_URL_SCRIPT:
            return self.current_url
        if script == AT_BOTTOM_SCRIPT:
            return True
        if script == OUTLINE_SCRIPT:
            return {"count": 0, "invalid": []}
        return None

    def set_script_timeout(self, time_to_wait: float) -> None:
        """Record the script timeout instead of sending it.

        Args:
            time_to_wait: The timeout, in seconds.

        Raises:
            OverflowError: If more than ``MAX_RECORDED_CALLS`` timeouts were recorded.
        """
        self._fail_if_asked()
        if len(self._script_timeouts) >= MAX_RECORDED_CALLS:
            raise OverflowError(f"more than {MAX_RECORDED_CALLS} script timeouts recorded")
        self._script_timeouts.append(time_to_wait)

    def get_screenshot_as_png(self) -> bytes:
        """Return the configured picture, or raise the configured error.

        Returns:
            The picture given to the constructor.

        Raises:
            Exception: The configured ``screenshot_error``, when there is one.
        """
        self._fail_if_asked()
        self._screenshot_count += 1
        if self._stop_on_screenshot is not None:
            self._stop_on_screenshot.cancel()
        if self._screenshot_error is not None:
            raise self._screenshot_error
        return self._screenshot

    def quit(self) -> None:
        """Count the call, then fail if told to.

        Raises:
            Exception: The configured ``quit_error``, when there is one.
        """
        self._quit_count += 1
        if self._quit_error is not None:
            raise self._quit_error

    def _next_ready_state(self) -> str:
        """Count one ready-state read and answer it.

        Raises:
            TimeoutException: During the uncommitted steps.
            OverflowError: If more than ``MAX_RECORDED_CALLS`` reads were made for one page.
        """
        if self._ready_state_reads >= MAX_RECORDED_CALLS:
            raise OverflowError(f"more than {MAX_RECORDED_CALLS} ready-state reads recorded")
        self._ready_state_reads += 1
        answered = self._ready_state_reads - self._uncommitted_steps
        if answered <= 0:
            raise TimeoutException("navigation not committed yet (fake)")
        if answered <= self._loading_steps:
            return LOADING_STATE
        return self._ready_state

    def _fail_if_asked(self) -> None:
        """Raise the configured ``command_error``, as a lost chromedriver would.

        Once ``stop_on_screenshot`` has been raised, ``error_after_stop`` is raised as well.
        """
        if self._command_error is not None:
            raise self._command_error
        stop = self._stop_on_screenshot
        if self._error_after_stop is not None and stop is not None and stop.is_cancelled:
            raise self._error_after_stop
