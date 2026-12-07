from typing import Final

import pytest
from scrapelab.core.errors import UrlNotAllowedError
from scrapelab.core.paginators.url_pattern_paginator import UrlPatternPaginator
from scrapelab.core.policy.url_policy import UrlPolicy

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()
PATTERN: Final[str] = PAGES.url("listing/page-{page}.html")


class TestUrlPatternPaginator:
    """Behaviour of UrlPatternPaginator with valid and refused patterns."""

    def _policy(self) -> UrlPolicy:
        """A policy that allows only the test site's host."""
        return UrlPolicy(PAGES.url("listing/page-1.html"))

    def test_next_page_number_is_put_into_the_pattern(self) -> None:
        """After page n comes the pattern filled with n + 1."""
        paginator = UrlPatternPaginator(PATTERN, self._policy())
        first = paginator.next_url(PAGES.page("listing/page-1.html", 1))
        later = paginator.next_url(PAGES.page("listing/page-3.html", 3))
        assert first == PAGES.url("listing/page-2.html")
        assert later == PAGES.url("listing/page-4.html")

    def test_other_braces_are_kept_and_address_is_normalised(self) -> None:
        """Only ``{page}`` is replaced; the policy normalises the host's case."""
        pattern = "HTTP://127.0.0.1:8000/search?q={x}&p={page}"
        paginator = UrlPatternPaginator(pattern, self._policy())
        next_address = paginator.next_url(PAGES.inline("<p>x</p>", page_number=4))
        assert next_address == "http://127.0.0.1:8000/search?q={x}&p=5"

    @pytest.mark.parametrize(
        "pattern",
        [PAGES.url("listing/page.html"), PAGES.url("{page}/page-{page}.html"), ""],
    )
    def test_pattern_needs_exactly_one_placeholder(self, pattern: str) -> None:
        """A pattern without ``{page}``, or with it twice, is refused at construction."""
        with pytest.raises(ValueError, match="exactly once"):
            UrlPatternPaginator(pattern, self._policy())

    def test_placeholder_in_the_fragment_is_refused(self) -> None:
        """The policy drops the fragment, so every page would be the same address."""
        with pytest.raises(ValueError, match="does not change"):
            UrlPatternPaginator(PAGES.url("listing/all.html#page-{page}"), self._policy())

    def test_pattern_for_another_site_is_refused_at_construction(self) -> None:
        """A pattern leading off the run's site fails before the run starts."""
        with pytest.raises(UrlNotAllowedError):
            UrlPatternPaginator("https://evil.example.net/page-{page}", self._policy())
