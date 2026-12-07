from typing import Final

from selenium.webdriver.remote.webdriver import WebDriver

from scrapelab.core.errors import BrowserError
from scrapelab.core.sources.driver_factory import DriverFactory


class FakeDriverFactory(DriverFactory):
    """Hands out a given browser stand-in, or fails like a machine without Chrome.

    Attributes:
        create_count: How many times ``create()`` was called.
    """

    def __init__(self, driver: WebDriver | None) -> None:
        """Create a factory.

        Args:
            driver: The browser every ``create()`` returns; ``None`` makes every
                ``create()`` raise ``BrowserError``.
        """
        self._driver: Final[WebDriver | None] = driver
        self._create_count = 0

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
