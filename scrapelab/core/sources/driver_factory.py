from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from selenium.webdriver.remote.webdriver import WebDriver


class DriverFactory(ABC):
    """Base class for how a browser is started for one run."""

    @abstractmethod
    def create(self) -> WebDriver:
        """Start a browser.

        The caller owns the browser and must call its ``quit()`` when done.

        Returns:
            A running browser, ready to load pages.

        Raises:
            BrowserError: If the browser cannot be started.
        """
