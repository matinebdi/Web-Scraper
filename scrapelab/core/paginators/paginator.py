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
            UrlNotAllowedError: If the next address leads off the run's site.
            ExtractionError: If the next-page selector is not valid CSS.
        """
