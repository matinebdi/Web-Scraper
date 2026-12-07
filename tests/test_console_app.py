import io
from collections.abc import Iterator
from typing import Final

import pytest
import requests

from scrapelab.core.crawl.console_app import (
    EXIT_BAD_INPUT,
    EXIT_BLOCKED,
    EXIT_COMPLETED,
    EXIT_FAILED,
    ConsoleApp,
)
from scrapelab.core.crawl.console_observer import ConsoleObserver
from scrapelab.core.crawl.job_planner import JobPlanner
from scrapelab.core.crawl.scrape_service import ScrapeService
from scrapelab.core.sources.chrome_driver_factory import ChromeDriverFactory
from tests.support.sample_site import SampleSite

ROBOTS_PATH: Final[str] = "/robots.txt"


@pytest.fixture
def http_session() -> Iterator[requests.Session]:
    """Hand a test a real HTTP session and close it afterwards.

    Yields:
        A new ``requests.Session``.
    """
    with requests.Session() as session:
        yield session


class TestConsoleApp:
    """Behaviour of ConsoleApp: a one-page run printed for the console."""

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

    def _run(self, session: requests.Session, url: str) -> tuple[int, str]:
        """Run the console app on one address and collect what it printed.

        Returns:
            The exit code and everything printed, observer lines included.
        """
        stream = io.StringIO()
        service = ScrapeService(JobPlanner(session, ChromeDriverFactory()))
        app = ConsoleApp(service, ConsoleObserver(stream), stream)
        return app.run(url), stream.getvalue()
