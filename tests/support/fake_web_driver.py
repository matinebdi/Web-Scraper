from typing import Final

from selenium.common.exceptions import WebDriverException
from selenium.webdriver.remote.webdriver import WebDriver

PNG_SIGNATURE: Final[bytes] = b"\x89PNG\r\n\x1a\n"
FAKE_PNG: Final[bytes] = PNG_SIGNATURE + b"fake picture"
READY_STATE_SCRIPT_MARK: Final[str] = "document.readyState"
MAX_RECORDED_CALLS: Final[int] = 10_000


class FakeWebDriver(WebDriver):
    """Stands in for a browser so tests can drive the browser code without Chrome.

    It answers only what the page source and the recorder ask before a page is scanned:
    navigation, the document's ready state, the address and screenshots. Any other script
    answers ``None``. No connection is opened, so the base class is never initialised.

    Attributes:
        visited: Every address passed to ``get()``, oldest first.
        screenshot_count: How many screenshots were asked for.
        quit_count: How many times ``quit()`` was called.
    """

    def __init__(
        self,
        ready_state: str = "complete",
        screenshot: bytes = FAKE_PNG,
        screenshot_error: WebDriverException | None = None,
    ) -> None:
        """Create a browser stand-in.

        Args:
            ready_state: What ``document.readyState`` always answers.
            screenshot: The picture every screenshot returns.
            screenshot_error: Raised by every screenshot instead, when given.
        """
        self._ready_state: Final[str] = ready_state
        self._screenshot: Final[bytes] = screenshot
        self._screenshot_error: Final[WebDriverException | None] = screenshot_error
        self._visited: Final[list[str]] = []
        self._screenshot_count = 0
        self._quit_count = 0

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
    def current_url(self) -> str:
        """The address of the last ``get()``, or ``about:blank`` before the first."""
        return self._visited[-1] if self._visited else "about:blank"

    @property
    def page_source(self) -> str:
        """A minimal empty document."""
        return "<html><head></head><body></body></html>"

    def get(self, url: str) -> None:
        """Record the address instead of loading it.

        Args:
            url: The address to "load".

        Raises:
            OverflowError: If more than ``MAX_RECORDED_CALLS`` addresses were recorded.
        """
        if len(self._visited) >= MAX_RECORDED_CALLS:
            raise OverflowError(f"more than {MAX_RECORDED_CALLS} addresses recorded")
        self._visited.append(url)

    def execute_script(self, script: str, *args: object) -> object:
        """Answer the ready-state script; every other script answers ``None``.

        Args:
            script: The JavaScript the caller would run.
            *args: Its arguments, ignored.

        Returns:
            The configured ready state for a script that reads it, otherwise ``None``.
        """
        if READY_STATE_SCRIPT_MARK in script:
            return self._ready_state
        return None

    def get_screenshot_as_png(self) -> bytes:
        """Return the configured picture, or raise the configured error.

        Returns:
            The picture given to the constructor.

        Raises:
            WebDriverException: The configured ``screenshot_error``, when there is one.
        """
        self._screenshot_count += 1
        if self._screenshot_error is not None:
            raise self._screenshot_error
        return self._screenshot

    def quit(self) -> None:
        """Count the call; there is nothing to shut down."""
        self._quit_count += 1
