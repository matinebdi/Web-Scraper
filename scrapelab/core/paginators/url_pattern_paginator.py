from typing import Final

from scrapelab.core.models import FetchedPage
from scrapelab.core.paginators.paginator import Paginator
from scrapelab.core.policy.url_policy import UrlPolicy

PAGE_PLACEHOLDER: Final[str] = "{page}"
FIRST_PAGE_NUMBER: Final[int] = 1


class UrlPatternPaginator(Paginator):
    """Builds the next address by putting the next page number into the user's pattern.

    The start page counts as page 1, so after page n the next address is the pattern with
    ``{page}`` replaced by n + 1. Only ``{page}`` is replaced; any other braces in the
    pattern are kept as written.

    A pattern cannot know where the listing ends, so this paginator never returns None:
    the run stops when it reaches its page limit (``max_pages``), when a built address
    fails to download (for example with 404 after the last page), or when it is
    cancelled.
    """

    def __init__(self, pattern: str, policy: UrlPolicy) -> None:
        """Create a paginator for the user's address pattern.

        Args:
            pattern: Absolute address containing ``{page}`` exactly once, such as
                ``https://example.com/catalogue/page-{page}.html``.
            policy: The run's address policy; every built address must pass it.

        Raises:
            ValueError: If ``{page}`` does not appear exactly once in the pattern, or the
                page number does not change the address (it sits in the ``#fragment``,
                which the policy drops).
            UrlNotAllowedError: If the addresses built for pages 1 and 2 are refused by the
                policy, so a pattern for another site fails before the run starts.
        """
        placeholders = pattern.count(PAGE_PLACEHOLDER)
        if placeholders != 1:
            message = f"the pattern must contain {PAGE_PLACEHOLDER} exactly once"
            raise ValueError(f"{message}, found it {placeholders} times in {pattern!r}")
        first = policy.check(pattern.replace(PAGE_PLACEHOLDER, str(FIRST_PAGE_NUMBER)))
        second = policy.check(pattern.replace(PAGE_PLACEHOLDER, str(FIRST_PAGE_NUMBER + 1)))
        if first == second:
            raise ValueError(f"the page number does not change the address in {pattern!r}")
        self._pattern: Final[str] = pattern
        self._policy: Final[UrlPolicy] = policy

    def next_url(self, page: FetchedPage) -> str | None:
        """Build the address of the page after this one.

        Args:
            page: The page just scraped; only its ``page_number`` is read.

        Returns:
            The pattern with ``{page}`` replaced by ``page.page_number + 1``, normalised
            by the policy. Never None.

        Raises:
            UrlNotAllowedError: If the built address is refused by the policy.
        """
        address = self._pattern.replace(PAGE_PLACEHOLDER, str(page.page_number + 1))
        return self._policy.check(address)
