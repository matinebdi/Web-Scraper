import io
from typing import Final

import pytest
import requests

from scrapelab.core.crawl.console_app import (
    CONSOLE_PAGES,
    EXIT_BAD_INPUT,
    EXIT_BLOCKED,
    EXIT_COMPLETED,
    EXIT_FAILED,
    EXIT_PAGE_LIMIT,
    NO_NEXT_PAGE,
    ConsoleApp,
)
from scrapelab.core.crawl.console_observer import ConsoleObserver
from scrapelab.core.crawl.job_planner import JobPlanner
from scrapelab.core.crawl.scrape_service import ScrapeService
from scrapelab.core.limits import MAX_PAGES
from scrapelab.core.sources.chrome_driver_factory import ChromeDriverFactory
from tests.support.fake_driver_factory import FakeDriverFactory
from tests.support.sample_site import SampleSite

ROBOTS_PATH: Final[str] = "/robots.txt"
FIRST_LISTING_PATH: Final[str] = "/listing/page-1.html"


class TestConsoleApp:
    """Behaviour of ConsoleApp: a run printed for the console, one page unless asked."""

    def test_home_page_prints_verdict_page_and_datasets(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """The home page completes with code 0 and every part of the report printed."""
        url = sample_site.url("/index.html")
        code, output = self._run(http_session, url)
        assert code == EXIT_COMPLETED
        assert f"robots.txt allows {url}" in output
        assert f"Page 1 scraped: {url} (HTTP 200, " in output
        assert " characters, " in output
        assert "Datasets found: 5" in output
        assert "  Links [links]: " in output
        assert "  JSON-LD [json_ld]: " in output
        assert "(page_url, text, url)" in output
        assert "Result: COMPLETED - " in output
        assert sample_site.hits == (ROBOTS_PATH, "/index.html")

    def test_tables_are_summarised_by_name(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Each table of the tables page gets its own summary line with rows and columns."""
        code, output = self._run(http_session, sample_site.url("/tables.html"))
        assert code == EXIT_COMPLETED
        assert "  Shipping rates [table]: 3 rows, 4 columns (page_url, Zone, Days, Price)" in output
        assert "  raw [table]: 3 rows, 4 columns" in output

    def test_blocked_address_prints_the_rule_and_a_nonzero_code(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A page robots.txt forbids is not requested; the rule is shown; the code is not 0."""
        url = sample_site.url("/private/staff.html")
        code, output = self._run(http_session, url)
        assert code == EXIT_BLOCKED
        assert f"robots.txt BLOCKS {url} (User-agent: *; Disallow: /private/;" in output
        assert "Datasets found: 0" in output
        assert "Result: BLOCKED - " in output
        assert sample_site.hits == (ROBOTS_PATH,)

    def test_refused_address_fails_with_a_message(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """An address that is not http or https ends with a message and code 1."""
        code, output = self._run(http_session, "file:///etc/passwd")
        assert code == EXIT_FAILED
        assert "Result: FAILED - The run could not start: " in output
        assert "Traceback" not in output

    def test_blank_address_is_reported_as_bad_input(self, http_session: requests.Session) -> None:
        """An empty address prints one message, no traceback, and the bad-input code."""
        code, output = self._run(http_session, "   ")
        assert code == EXIT_BAD_INPUT
        assert output == "Cannot scrape '   ': the address is empty\n"

    def test_defaults_scrape_one_page_without_a_next_page(self) -> None:
        """Unless asked otherwise a console run is one page with no next-page setting."""
        assert CONSOLE_PAGES == 1
        assert NO_NEXT_PAGE == ""

    def test_next_link_runs_several_pages(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Two pages by next link stop at the page limit, with code 5 and both pages printed."""
        url = sample_site.url(FIRST_LISTING_PATH)
        code, output = self._run(http_session, url, 2, "a.next")
        assert code == EXIT_PAGE_LIMIT
        assert f"Page 1 scraped: {url}" in output
        assert "Page 2 scraped: " in output
        assert "Result: PAGE_LIMIT - " in output
        assert sample_site.hits == (ROBOTS_PATH, FIRST_LISTING_PATH, "/listing/page-2.html")

    @pytest.mark.parametrize("max_pages", [0, -1, MAX_PAGES + 1])
    def test_page_count_out_of_range_is_bad_input(
        self, sample_site: SampleSite, http_session: requests.Session, max_pages: int
    ) -> None:
        """A page count outside 1 to ``MAX_PAGES`` is refused before anything is requested."""
        code, output = self._run(http_session, sample_site.url(FIRST_LISTING_PATH), max_pages)
        assert code == EXIT_BAD_INPUT
        assert "page count" in output
        assert sample_site.hits == ()

    @pytest.mark.parametrize(
        ("next_page", "reason"),
        [
            ("   ", "blank"),
            ("a.next[[", "not valid CSS"),
            ("https://other.example.org/page-{page}.html", "may only visit"),
            ("SITE/listing/page-1.html#{page}", "does not change the address"),
            ("SITE/listing/page-{page}-{page}.html", "exactly once"),
        ],
    )
    def test_unusable_next_page_is_bad_input(
        self,
        sample_site: SampleSite,
        http_session: requests.Session,
        next_page: str,
        reason: str,
    ) -> None:
        """A next-page value the run could not use is refused before anything is requested.

        ``SITE`` in a value stands for the sample site's root address.
        """
        url = sample_site.url(FIRST_LISTING_PATH)
        site_root = sample_site.url("/").removesuffix("/")
        code, output = self._run(http_session, url, 2, next_page.replace("SITE", site_root))
        assert code == EXIT_BAD_INPUT
        assert reason in output
        assert "Traceback" not in output
        assert sample_site.hits == ()

    def _run(
        self,
        session: requests.Session,
        url: str,
        max_pages: int = CONSOLE_PAGES,
        next_page: str = NO_NEXT_PAGE,
    ) -> tuple[int, str]:
        """Run the console app on one address and collect what it printed.

        Returns:
            The exit code and everything printed, observer lines included.
        """
        stream = io.StringIO()
        service = ScrapeService(JobPlanner(session, ChromeDriverFactory(), FakeDriverFactory(None)))
        app = ConsoleApp(service, ConsoleObserver(stream), stream)
        return app.run(url, max_pages, next_page), stream.getvalue()
