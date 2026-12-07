from typing import Final

from scrapelab.core.paginators.no_paginator import NoPaginator

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()


class TestNoPaginator:
    """Behaviour of NoPaginator."""

    def test_page_with_next_link_still_ends_the_run(self) -> None:
        """Even a page that links onward has no next page."""
        assert NoPaginator().next_url(PAGES.page("listing/page-1.html")) is None

    def test_any_page_ends_the_run(self) -> None:
        """Every page, whatever its number, is the last one."""
        assert NoPaginator().next_url(PAGES.inline("<p>x</p>", page_number=7)) is None
