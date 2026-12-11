from abc import ABC, abstractmethod

from scrapelab.core.errors import BrowserError
from scrapelab.core.models import FetchedPage


class PageSource(ABC):
    """Base class for how a run gets its pages, one at a time.

    A run calls ``open()`` once, then ``fetch()`` for each page, then ``close()``, which it
    calls in every case, also after an error.
    """

    @abstractmethod
    def open(self) -> None:
        """Get ready to fetch; called once before the first page.

        Raises:
            BrowserError: If the source needs a browser and it cannot be started.
        """

    @abstractmethod
    def fetch(self, url: str, page_number: int) -> FetchedPage:
        """Download one page.

        Args:
            url: Absolute address of the page, already accepted by the run's ``UrlPolicy``.
            page_number: Position of the page in the run, starting at 1.

        Returns:
            The page as it arrived, with its address after redirects.

        Raises:
            FetchError: If the page cannot be downloaded.
            UrlNotAllowedError: If the address, or a redirect hop, is refused by the policy;
                the refused address is not read.
            RobotsDisallowedError: If a redirect leads to an address robots.txt does not
                allow; that page is not read.
            RobotsUnavailableError: If robots.txt has to be asked about a redirect and
                cannot be read.
            DataLimitError: If the page is larger than ``MAX_RESPONSE_BYTES``.
            BrowserError: If the source uses a browser and the browser fails.
            RunCancelledError: If the user stopped the run while the page was being
                downloaded or loaded.
        """

    @abstractmethod
    def close(self) -> None:
        """Release what ``open()`` acquired; always called, also after an error."""

    def present(self, url: str) -> None:
        """Show a page to the user without reading it, so they can sign in there.

        Only a source with a window on the screen can; this one has none.

        Args:
            url: Absolute address of the page.

        Raises:
            BrowserError: Always, since this way of loading pages has no window to sign in
                with.
            UrlNotAllowedError: In a subclass that can, if the address is refused.
            RunCancelledError: In a subclass that can, if the user stopped the run meanwhile.
        """
        message = "this way of loading pages has no window to sign in with"
        raise BrowserError(f"{message}; choose Chrome, in its own window, to sign in at {url}")
