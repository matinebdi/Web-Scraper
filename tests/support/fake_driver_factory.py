from typing import Final

from selenium.webdriver.remote.webdriver import WebDriver

from scrapelab.core.errors import BrowserError
from scrapelab.core.sources.driver_factory import DriverFactory


class FakeDriverFactory(DriverFactory):
    """Hands out a given browser stand-in, or fails like a machine without Chrome.

    Attributes:
        create_count: How many times ``create()`` was called.
        show_window: Whether the factory says its browsers have a window on the screen.
    """

    def __init__(self, driver: WebDriver | None, show_window: bool = False) -> None:
        """Create a factory.

        Args:
            driver: The browser every ``create()`` returns; ``None`` makes every
                ``create()`` raise ``BrowserError``.
            show_window: Whether to pass for a factory whose browsers have a window.
        """
        self._driver: Final[WebDriver | None] = driver
        self._show_window: Final[bool] = show_window
        self._create_count = 0

    @property
    def show_window(self) -> bool:
        """Whether the factory says its browsers have a window on the screen."""
        return self._show_window

    @property
    def create_count(self) -> int:
        """How many times ``create()`` was called."""
        return self._create_count

    def create(self) -> WebDriver:
        """Return the configured browser.

        Returns:
            The browser given to the constructor.

        Raises:
            BrowserError: If the factory was given no browser.
        """
        self._create_count += 1
        if self._driver is None:
            raise BrowserError("Chrome is not installed (fake)")
        return self._driver
