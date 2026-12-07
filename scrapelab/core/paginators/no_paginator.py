from scrapelab.core.models import FetchedPage
from scrapelab.core.paginators.paginator import Paginator


class NoPaginator(Paginator):
    """Ends every run after its first page."""

    def next_url(self, page: FetchedPage) -> str | None:
        """Report that no page follows.

        Args:
            page: The page just scraped; not read.

        Returns:
            Always None, so the run stops after this page.
        """
        return None
