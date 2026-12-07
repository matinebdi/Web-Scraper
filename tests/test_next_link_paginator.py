from typing import Final

import pytest
from scrapelab.core.errors import ExtractionError, UrlNotAllowedError
from scrapelab.core.paginators.next_link_paginator import NextLinkPaginator
from scrapelab.core.policy.url_policy import UrlPolicy

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()
NEXT_SELECTOR: Final[str] = "a.next"


class TestNextLinkPaginator:
    """Behaviour of NextLinkPaginator on the listing pages and on unsafe links."""

    def _paginator(self, selector: str = NEXT_SELECTOR) -> NextLinkPaginator:
        """A paginator whose policy allows only the test site's host."""
        return NextLinkPaginator(selector, UrlPolicy(PAGES.url("listing/page-1.html")))

    def test_listing_is_followed_to_its_end(self) -> None:
        """Page 1 leads to page 2, page 2 to page 3, and page 3 ends the listing."""
        paginator = self._paginator()
        first = paginator.next_url(PAGES.page("listing/page-1.html", 1))
        second = paginator.next_url(PAGES.page("listing/page-2.html", 2))
        last = paginator.next_url(PAGES.page("listing/page-3.html", 3))
        assert first == PAGES.url("listing/page-2.html")
        assert second == PAGES.url("listing/page-3.html")
        assert last is None

    def test_match_without_href_ends_the_listing(self) -> None:
        """An element without ``href``, or with an empty one, gives no next page."""
        paginator = self._paginator()
        assert paginator.next_url(PAGES.inline("<a class='next'>Next</a>")) is None
        assert paginator.next_url(PAGES.inline("<a class='next' href=' '>Next</a>")) is None

    def test_only_the_first_match_counts(self) -> None:
        """With several matches, the first one in the document is followed."""
        html = "<a class='next' href='b.html'>1</a><a class='next' href='c.html'>2</a>"
        assert self._paginator().next_url(PAGES.inline(html)) == PAGES.url("b.html")

    @pytest.mark.parametrize("href", ["inline.html", "#top", "/inline.html#again", ""])
    def test_link_back_to_the_same_page_ends_the_listing(self, href: str) -> None:
        """A link to the page itself would loop, so it ends the listing."""
        html = f"<a class='next' href='{href}'>Next</a>"
        assert self._paginator().next_url(PAGES.inline(html)) is None

    def test_link_to_another_site_is_refused(self) -> None:
        """An off-site next link raises the policy's error instead of being followed."""
        html = "<a class='next' href='https://evil.example.net/page-2'>Next</a>"
        with pytest.raises(UrlNotAllowedError, match="evil.example.net"):
            self._paginator().next_url(PAGES.inline(html))

    def test_link_with_another_scheme_is_refused(self) -> None:
        """A ``javascript:`` next link is refused by the policy."""
        html = "<a class='next' href='javascript:load(2)'>Next</a>"
        with pytest.raises(UrlNotAllowedError):
            self._paginator().next_url(PAGES.inline(html))

    def test_text_node_match_has_no_href(self) -> None:
        """A selector that ends in ``::text`` matches text, which has no ``href``."""
        paginator = self._paginator("a.next::text")
        assert paginator.next_url(PAGES.page("listing/page-1.html")) is None

    @pytest.mark.parametrize("selector", ["a[", "", "li:nth-child(x)"])
    def test_invalid_selector_is_refused_at_construction(self, selector: str) -> None:
        """A selector that is not valid CSS fails before any page is read."""
        with pytest.raises(ExtractionError, match="next-page selector"):
            self._paginator(selector)
