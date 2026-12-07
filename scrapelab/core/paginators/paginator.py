from abc import ABC, abstractmethod

from scrapelab.core.models import FetchedPage


class Paginator(ABC):
    """Base class for how the address of the next page is found."""

    @abstractmethod
    def next_url(self, page: FetchedPage) -> str | None:
        """Find the address of the page after this one.

        Args:
            page: The page just scraped.

        Returns:
            The next address, already accepted by the run's ``UrlPolicy``, or None when the
            listing ends.

        Raises:
            UrlNotAllowedError: If the next address is refused by the run's policy: another
                site, another scheme or port, credentials, or a malformed or overlong
                address. The refusal is reported, not turned into the end of the listing.
            ExtractionError: If the page cannot be parsed to find the next address. A
                next-page selector that is not valid CSS is refused earlier, when the
                paginator is created.
        """
