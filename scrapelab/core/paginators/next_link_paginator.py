from typing import Final

from cssselect import SelectorError
from parsel import Selector, css2xpath

from scrapelab.core.errors import ExtractionError
from scrapelab.core.models import FetchedPage
from scrapelab.core.paginators.paginator import Paginator
from scrapelab.core.policy.url_policy import UrlPolicy

PROBE_HTML: Final[str] = "<html><body></body></html>"
ELEMENT_XPATH: Final[str] = "self::*"


class NextLinkPaginator(Paginator):
    """Follows the link the user's next-page selector matches.

    The first element the selector matches gives the next address through its ``href``,
    joined to the page address and checked by the run's ``UrlPolicy``. The listing ends
    when nothing matches, when the element has no ``href`` (or an empty one), or when the
    link leads back to the page itself, which would otherwise loop until the page limit.
    """

    def __init__(self, selector: str, policy: UrlPolicy) -> None:
        """Create a paginator for the user's next-page selector.

        Args:
            selector: CSS selector of the next-page link, such as ``a.next`` or
                ``li.next > a``.
            policy: The run's address policy; every next address must pass it.

        Raises:
            ExtractionError: If the selector is blank or not valid CSS.
        """
        try:
            xpath = css2xpath(selector.strip())
            Selector(text=PROBE_HTML, type="html").xpath(xpath)
        except (SelectorError, ValueError) as error:
            message = f"the next-page selector {selector!r} is not valid CSS: {error}"
            raise ExtractionError(message) from error
        self._xpath: Final[str] = xpath
        self._policy: Final[UrlPolicy] = policy

    def next_url(self, page: FetchedPage) -> str | None:
        """Find the address the next-page link points to.

        Args:
            page: The page just scraped; relative links are joined to its ``url``.

        Returns:
            The next address, normalised and accepted by the policy, or None when nothing
            matches, the match has no ``href``, or the link points back to this page.

        Raises:
            ExtractionError: If the page cannot be parsed.
            UrlNotAllowedError: If the link leads to another site, uses a scheme other
                than http or https, or is malformed; the policy's refusal is not hidden.
        """
        try:
            document = Selector(text=page.html, type="html")
        except (ValueError, SyntaxError) as error:
            raise ExtractionError(f"the page {page.url} cannot be parsed: {error}") from error
        matches = document.xpath(self._xpath)
        if not matches or not matches[0].xpath(ELEMENT_XPATH):
            return None
        href = matches[0].attrib.get("href", "").strip()
        if not href:
            return None
        next_address = self._policy.resolve(page.url, href)
        if next_address == self._policy.check(page.url):
            return None
        return next_address
