import logging
import posixpath
import threading
import time
from typing import Final
from urllib.parse import unquote

import pytest
import requests

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.crawl.crawl_plan import CrawlPlan
from scrapelab.core.crawl.job_planner import JobPlanner
from scrapelab.core.crawl.scrape_service import ScrapeService
from scrapelab.core.errors import BrowserError
from scrapelab.core.extractors.extractor import Extractor
from scrapelab.core.limits import (
    MAX_COLUMNS_PER_DATASET,
    MAX_DATASETS,
    MAX_PAGES,
    MIN_DELAY_SECONDS,
)
from scrapelab.core.models import (
    DatasetKind,
    Dataset,
    ExtractMode,
    FetchedPage,
    FetchMode,
    FieldSpec,
    LogLevel,
    RobotsVerdict,
    RunStatus,
    ScrapeJob,
    ScrapeResult,
)
from scrapelab.core.policy.robots_gate import RobotsGate
from scrapelab.core.policy.robots_rule_finder import RobotsRuleFinder
from scrapelab.core.policy.url_policy import UrlPolicy
from scrapelab.core.sources.chrome_driver_factory import ChromeDriverFactory
from scrapelab.core.sources.page_source import PageSource
from tests.support.fake_driver_factory import FakeDriverFactory
from tests.support.fake_page_source import FakePageSource
from tests.support.recording_observer import RecordingObserver
from tests.support.robots_mode import RobotsMode
from tests.support.sample_site import SampleSite
from tests.support.sample_site_handler import DISGUISED_STAFF_REDIRECTS
from tests.support.trickle_mode import TrickleMode
from tests.support.trickle_server import TrickleServer

ROBOTS_PATH: Final[str] = "/robots.txt"
FIRST_LISTING_PATH: Final[str] = "/listing/page-1.html"
LISTING_PATHS: Final[tuple[str, ...]] = (
    FIRST_LISTING_PATH,
    "/listing/page-2.html",
    "/listing/page-3.html",
)
LISTING_FIELDS: Final[tuple[FieldSpec, ...]] = (
    FieldSpec("title", "h2.title", ""),
    FieldSpec("price", "span.price", ""),
    FieldSpec("link", "a.more", "href"),
)
RECORDS_PER_PAGE: Final[int] = 4
ALL_KINDS: Final[frozenset[DatasetKind]] = frozenset(DatasetKind) - {DatasetKind.RECORDS}
LONG_DELAY_SECONDS: Final[float] = 30.0
CANCEL_AFTER_SECONDS: Final[float] = 0.5
PROMPT_STOP_SECONDS: Final[float] = 5.0
LOOP_PAGE_A: Final[str] = '<html><body><h1>A</h1><a class="next" href="b.html">B</a></body></html>'
LOOP_PAGE_B: Final[str] = '<html><body><h1>B</h1><a class="next" href="a.html">A</a></body></html>'
SINGLE_PAGE: Final[str] = "<html><body><h1>Only page</h1></body></html>"
STAFF_PATH: Final[str] = "/private/staff.html"
TRAIL_TO_PRIVATE: Final[str] = "/trail/to-private.html"
TRAIL_TO_REDIRECT: Final[str] = "/trail/to-redirect.html"
WIDE_TABLE_COLUMNS: Final[int] = MAX_COLUMNS_PER_DATASET // 2 + 1
LONG_TRICKLE_SECONDS: Final[float] = 10.0
PROMPT_CUT_SECONDS: Final[float] = CANCEL_AFTER_SECONDS + 1.0
HANGUP_WAIT_SECONDS: Final[float] = 2.0
SERVICE_LOGGER: Final[str] = "scrapelab.core.crawl.scrape_service"
TRAIL_TO_ENCODED: Final[str] = "/trail/to-encoded.html"
DISGUISED_FORMS: Final[tuple[tuple[str, str, str], ...]] = (
    ("/private%2Fstaff.html", "encoded-slash", "/redirect/encoded-slash"),
    ("/listing/..%2Fprivate%2Fstaff.html", "encoded-dot-slash", "/redirect/encoded-dot-slash"),
    ("/listing/..%5Cprivate%5Cstaff.html", "encoded-backslash", "/redirect/encoded-backslash"),
    ("/listing/..\\private\\staff.html", "backslash", "/redirect/backslash"),
)
AMBIGUOUS_PATH_REFUSAL: Final[str] = "backslash or an encoded slash"
MANY_TABLES: Final[int] = 57
SECOND_PAGE_TABLES: Final[tuple[str, ...]] = ("Extra 1", "Extra 2", "Extra 3", "Table 1", "Table 2")


class FakeSourcePlanner(JobPlanner):
    """Plans like the real planner, then swaps in a given page source.

    The policy, robots gate, extractors and paginator stay real; only the pages come from
    memory, so a test can see every ``open``, ``fetch`` and ``close`` the service makes.
    """

    def __init__(self, session: requests.Session, source: PageSource) -> None:
        """Create a planner that hands out one given page source.

        Args:
            session: HTTP session the real robots gate downloads robots.txt with.
            source: The page source every plan uses.
        """
        super().__init__(session, FakeDriverFactory(None), FakeDriverFactory(None))
        self._given_source = source

    def plan(self, job: ScrapeJob, observer: CrawlObserver, cancel: CancelFlag) -> CrawlPlan:
        """Build the real plan, then replace its page source.

        Args:
            job: What the test asks for.
            observer: Receives the preview pictures of a browser run.
            cancel: The run's stop request.

        Returns:
            The real plan with the given page source.
        """
        real = super().plan(job, observer, cancel)
        return CrawlPlan(real.robots, self._given_source, real.extractors, real.paginator)


class GivenExtractorsPlanner(JobPlanner):
    """Plans like the real planner, then swaps in given pages and extractors."""

    def __init__(
        self, session: requests.Session, source: PageSource, extractors: tuple[Extractor, ...]
    ) -> None:
        """Create a planner that hands out one page source and one set of extractors.

        Args:
            session: HTTP session the real robots gate downloads robots.txt with.
            source: The page source every plan uses.
            extractors: The extractors every plan uses, in this order.
        """
        super().__init__(session, FakeDriverFactory(None), FakeDriverFactory(None))
        self._given_source = source
        self._given_extractors = extractors

    def plan(self, job: ScrapeJob, observer: CrawlObserver, cancel: CancelFlag) -> CrawlPlan:
        """Build the real plan, then replace its page source and extractors.

        Args:
            job: What the test asks for.
            observer: Receives the preview pictures of a browser run.
            cancel: The run's stop request.

        Returns:
            The real plan with the given page source and extractors.
        """
        real = super().plan(job, observer, cancel)
        return CrawlPlan(real.robots, self._given_source, self._given_extractors, real.paginator)


class AllowingRobotsGate(RobotsGate):
    """A robots gate that allows every address without downloading anything."""

    def check(self, url: str) -> RobotsVerdict:
        """Allow the address.

        Args:
            url: The address about to be requested.

        Returns:
            An allowing verdict for the address as given, with no rule.
        """
        return RobotsVerdict(url=url, allowed=True, robots_url="", rule="")


class AllowingRobotsPlanner(JobPlanner):
    """Plans like the real planner, then swaps in a gate that allows everything.

    The page source stays real, so a test can reach the page request on a server that
    never answers robots.txt either.
    """

    def __init__(self, session: requests.Session) -> None:
        """Create a planner whose plans never download robots.txt.

        Args:
            session: HTTP session the pages are downloaded with.
        """
        super().__init__(session, ChromeDriverFactory(), FakeDriverFactory(None))
        self._gate_session = session

    def plan(self, job: ScrapeJob, observer: CrawlObserver, cancel: CancelFlag) -> CrawlPlan:
        """Build the real plan, then replace its robots gate.

        Args:
            job: What the test asks for.
            observer: Receives the preview pictures of a browser run.
            cancel: The run's stop request.

        Returns:
            The real plan with an ``AllowingRobotsGate``.
        """
        real = super().plan(job, observer, cancel)
        robots = AllowingRobotsGate(
            self._gate_session, UrlPolicy(job.start_url), RobotsRuleFinder(), cancel
        )
        return CrawlPlan(robots, real.source, real.extractors, real.paginator)


class StoppingExtractor(Extractor):
    """Raises the run's flag while it extracts, as if Stop were pressed just then."""

    def __init__(self, cancel: CancelFlag) -> None:
        """Remember the flag to raise.

        Args:
            cancel: The run's stop request.
        """
        self._cancel = cancel

    def extract(self, page: FetchedPage) -> tuple[Dataset, ...]:
        """Raise the flag and give one small dataset.

        Args:
            page: The page being extracted.

        Returns:
            One dataset with one row.
        """
        self._cancel.cancel()
        return (self._dataset(page, "Stopped", DatasetKind.HEADINGS, ("text",), [("x",)]),)


class CountingExtractor(Extractor):
    """Counts how often it is asked to extract, and finds nothing.

    Attributes:
        calls: How many times ``extract`` was called.
    """

    def __init__(self) -> None:
        """Start with no calls."""
        self.calls = 0

    def extract(self, page: FetchedPage) -> tuple[Dataset, ...]:
        """Count the call.

        Args:
            page: The page being extracted.

        Returns:
            No dataset.
        """
        self.calls += 1
        return ()


class ClosingFailsPageSource(FakePageSource):
    """A memory page source whose ``close()`` fails like a browser that will not quit."""

    def close(self) -> None:
        """Record the call, then fail.

        Raises:
            BrowserError: Always.
        """
        super().close()
        raise BrowserError("Chrome did not quit (fake)")


class TestScrapeService:
    """Behaviour of ScrapeService: every way a run can end, against the sample site."""

    def test_next_link_listing_completes_with_every_record(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Three pages by next link give 12 records and end ``COMPLETED``."""
        observer = RecordingObserver()
        result = self._run(http_session, self._listing_job(sample_site), observer)
        assert result.status is RunStatus.COMPLETED
        assert result.pages_scraped == 3
        assert self._record_titles(result) == 3 * RECORDS_PER_PAGE
        assert sample_site.hits == (ROBOTS_PATH, *LISTING_PATHS)
        assert observer.progress_calls == ((1, MAX_PAGES), (2, MAX_PAGES), (3, MAX_PAGES))
        assert [page.page_number for page, _ in observer.pages] == [1, 2, 3]
        assert observer.entries[-1].level is LogLevel.INFO
        assert result.message == observer.messages[-1]
        assert result.started_at.tzinfo is not None
        assert result.finished_at >= result.started_at

    def test_page_limit_stops_with_a_next_page_left(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """With ``max_pages=2`` the run stops at 8 records with ``PAGE_LIMIT``, unwaited."""
        observer = RecordingObserver()
        started = time.monotonic()
        result = self._run(http_session, self._listing_job(sample_site, max_pages=2), observer)
        assert result.status is RunStatus.PAGE_LIMIT
        assert result.pages_scraped == 2
        assert self._record_titles(result) == 2 * RECORDS_PER_PAGE
        assert sample_site.hits == (ROBOTS_PATH, *LISTING_PATHS[:2])
        assert observer.entries[-1].level is LogLevel.WARNING
        assert time.monotonic() - started < 2 * MIN_DELAY_SECONDS

    def test_page_pattern_ends_completed_when_the_next_page_is_missing(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A ``{page}`` pattern ends after page 3 because page 4 answers 404, with a warning."""
        pattern = sample_site.url("/listing/page-{page}.html")
        observer = RecordingObserver()
        result = self._run(http_session, self._listing_job(sample_site, pattern), observer)
        assert result.status is RunStatus.COMPLETED
        assert result.pages_scraped == 3
        assert self._record_titles(result) == 3 * RECORDS_PER_PAGE
        assert result.message == (
            "The listing ended after 3 pages because the next page could not be downloaded."
        )
        warnings = observer.messages_at(LogLevel.WARNING)
        assert len(warnings) == 1
        assert "Page 4" in warnings[0]
        assert sample_site.hits[-1] == "/listing/page-4.html"

    def test_disallowed_start_address_is_blocked_and_never_requested(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """robots.txt refuses the staff page: ``BLOCKED``, the rule shown, only robots.txt read."""
        url = sample_site.url("/private/staff.html")
        observer = RecordingObserver()
        result = self._run(http_session, self._auto_job(url), observer)
        assert result.status is RunStatus.BLOCKED
        assert result.pages_scraped == 0
        assert result.datasets == ()
        assert len(observer.verdicts) == 1
        assert not observer.verdicts[0].allowed
        assert observer.verdicts[0].rule == "User-agent: *\nDisallow: /private/"
        assert url in result.message
        assert "Disallow: /private/" in result.message
        assert sample_site.hits == (ROBOTS_PATH,)
        assert observer.entries[-1].level is LogLevel.WARNING

    def test_unreadable_robots_fails_without_requesting_the_page(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """robots.txt answering 503 ends the run ``FAILED`` before the page is requested."""
        sample_site.set_robots_mode(RobotsMode.SERVER_ERROR)
        observer = RecordingObserver()
        result = self._run(http_session, self._auto_job(sample_site.url("/index.html")), observer)
        assert result.status is RunStatus.FAILED
        assert "robots.txt" in result.message
        assert sample_site.hits == (ROBOTS_PATH,)
        assert observer.verdicts == ()
        assert observer.entries[-1].level is LogLevel.ERROR

    def test_first_page_server_error_fails(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A first page answering 503 ends the run ``FAILED`` with the status in the message."""
        observer = RecordingObserver()
        result = self._run(http_session, self._auto_job(sample_site.url("/error/503")), observer)
        assert result.status is RunStatus.FAILED
        assert result.pages_scraped == 0
        assert "503" in result.message
        assert observer.entries[-1].level is LogLevel.ERROR

    def test_refused_start_address_fails_without_any_request(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """An address with credentials is refused while planning; nothing is requested."""
        url = sample_site.url("/index.html").replace("http://", "http://user:pass@")
        observer = RecordingObserver()
        result = self._run(http_session, self._auto_job(url), observer)
        assert result.status is RunStatus.FAILED
        assert "could not start" in result.message
        assert sample_site.hits == ()
        assert observer.progress_calls == ()

    def test_redirect_to_another_host_fails_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A first page redirecting off-site fails, and the other host is never asked."""
        observer = RecordingObserver()
        url = sample_site.url("/redirect/outside")
        result = self._run(http_session, self._auto_job(url), observer)
        assert result.status is RunStatus.FAILED
        assert "localhost" in result.message
        assert sample_site.hits == (ROBOTS_PATH, "/redirect/outside")

    def test_off_site_next_link_fails_and_keeps_the_first_page(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A next link to another site ends the run ``FAILED`` after page 1, its data kept."""
        job = self._auto_job(sample_site.url("/index.html"), next_page='a[href^="https:"]')
        observer = RecordingObserver()
        result = self._run(http_session, job, observer)
        assert result.status is RunStatus.FAILED
        assert result.pages_scraped == 1
        assert "example.com" in result.message
        assert "Links" in {dataset.name for dataset in result.datasets}
        assert sample_site.hits == (ROBOTS_PATH, "/index.html")

    def test_invalid_selector_fails_without_any_request(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """An item selector that is not CSS ends the run ``FAILED`` before anything is asked."""
        job = self._listing_job(sample_site, item_selector="article[[")
        result = self._run(http_session, job, RecordingObserver())
        assert result.status is RunStatus.FAILED
        assert "not valid CSS" in result.message
        assert sample_site.hits == ()

    def test_browser_that_cannot_start_fails(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A browser job without Chrome ends ``FAILED``; only robots.txt was requested."""
        job = self._auto_job(sample_site.url("/index.html"), fetch_mode=FetchMode.BROWSER)
        service = ScrapeService(
            JobPlanner(http_session, FakeDriverFactory(None), FakeDriverFactory(None))
        )
        result = service.run(job, RecordingObserver(), CancelFlag())
        assert result.status is RunStatus.FAILED
        assert "Chrome" in result.message
        assert sample_site.hits == (ROBOTS_PATH,)

    def test_browser_job_refused_by_robots_never_starts_chrome(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """robots.txt is asked before the browser starts: a refused start is ``BLOCKED``."""
        factory = FakeDriverFactory(None)
        job = self._auto_job(sample_site.url(STAFF_PATH), fetch_mode=FetchMode.BROWSER)
        result = ScrapeService(JobPlanner(http_session, factory, FakeDriverFactory(None))).run(
            job, RecordingObserver(), CancelFlag()
        )
        assert result.status is RunStatus.BLOCKED
        assert factory.create_count == 0
        assert sample_site.hits == (ROBOTS_PATH,)

    @pytest.mark.parametrize(
        ("path", "robots_mode", "status"),
        [
            (STAFF_PATH, RobotsMode.FILE, RunStatus.BLOCKED),
            ("/only.html", RobotsMode.SERVER_ERROR, RunStatus.FAILED),
        ],
    )
    def test_source_is_not_opened_when_robots_refuses_or_fails(
        self,
        sample_site: SampleSite,
        http_session: requests.Session,
        path: str,
        robots_mode: RobotsMode,
        status: RunStatus,
    ) -> None:
        """A refused or unreadable robots.txt ends the run before ``open()``, so no ``close()``."""
        sample_site.set_robots_mode(robots_mode)
        source = FakePageSource({})
        result = self._run_fake(http_session, source, self._auto_job(sample_site.url(path)))
        assert result.status is status
        assert source.calls == ()

    def test_flag_raised_before_the_run_cancels_it_at_once(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A run whose flag is already raised scrapes nothing and ends ``CANCELLED``."""
        cancel = CancelFlag()
        cancel.cancel()
        observer = RecordingObserver()
        result = self._run(http_session, self._listing_job(sample_site), observer, cancel)
        assert result.status is RunStatus.CANCELLED
        assert result.pages_scraped == 0
        assert sample_site.hits == ()
        assert observer.entries[-1].level is LogLevel.WARNING

    def test_flag_raised_during_the_delay_stops_promptly(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A stop from another thread cuts a 30 s delay short and keeps page 1's records."""
        cancel = CancelFlag()
        job = self._listing_job(sample_site, delay_seconds=LONG_DELAY_SECONDS)
        timer = threading.Timer(CANCEL_AFTER_SECONDS, cancel.cancel)
        started = time.monotonic()
        timer.start()
        try:
            result = self._run(http_session, job, RecordingObserver(), cancel)
        finally:
            timer.cancel()
        assert time.monotonic() - started < PROMPT_STOP_SECONDS
        assert result.status is RunStatus.CANCELLED
        assert result.pages_scraped == 1
        assert self._record_titles(result) == RECORDS_PER_PAGE
        assert sample_site.hits == (ROBOTS_PATH, FIRST_LISTING_PATH)

    def test_auto_mode_on_the_home_page_finds_every_visible_kind(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """The home page has no table; the other five kinds each give one dataset."""
        observer = RecordingObserver()
        result = self._run(http_session, self._auto_job(sample_site.url("/index.html")), observer)
        assert result.status is RunStatus.COMPLETED
        assert result.pages_scraped == 1
        names = tuple(dataset.name for dataset in result.datasets)
        assert names == ("Links", "Images", "Headings", "Metadata", "JSON-LD")
        assert observer.verdicts[0].allowed
        assert sample_site.hits == (ROBOTS_PATH, "/index.html")

    def test_close_runs_after_a_completed_run(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """The source is opened once, used, and closed once."""
        url = sample_site.url("/only.html")
        source = FakePageSource({url: SINGLE_PAGE})
        result = self._run_fake(http_session, source, self._auto_job(url))
        assert result.status is RunStatus.COMPLETED
        assert source.calls == ("open", f"fetch {url}", "close")

    def test_close_runs_after_a_failed_page(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A first page that cannot be fetched ends ``FAILED`` and still closes the source."""
        url = sample_site.url("/only.html")
        source = FakePageSource({})
        result = self._run_fake(http_session, source, self._auto_job(url))
        assert result.status is RunStatus.FAILED
        assert source.calls == ("open", f"fetch {url}", "close")

    @pytest.mark.usefixtures("expects_program_error")
    def test_programming_error_ends_failed_keeps_data_and_is_logged(
        self,
        sample_site: SampleSite,
        http_session: requests.Session,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """An error that is not a ``ScraperError`` ends ``FAILED``, keeps page 1, is logged."""
        first = sample_site.url("/a.html")
        source = FakePageSource({first: LOOP_PAGE_A, sample_site.url("/b.html"): KeyError("bug")})
        observer = RecordingObserver()
        with caplog.at_level(logging.ERROR, logger=SERVICE_LOGGER):
            result = self._run_fake(
                http_session, source, self._auto_job(first, next_page="a.next"), observer
            )
        assert result.status is RunStatus.FAILED
        assert result.pages_scraped == 1
        assert "Headings" in {dataset.name for dataset in result.datasets}
        assert "unexpected error in the program (KeyError)" in result.message
        assert source.calls[-1] == "close"
        crashes = [record for record in caplog.records if record.name == SERVICE_LOGGER]
        assert len(crashes) == 1
        assert crashes[0].exc_info is not None
        assert crashes[0].exc_info[0] is KeyError
        assert observer.entries[-1].level is LogLevel.ERROR

    def test_flag_raised_between_extractors_cancels_the_page(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Stop during one extractor skips the next one and keeps nothing of the page."""
        url = sample_site.url("/only.html")
        cancel = CancelFlag()
        counting = CountingExtractor()
        planner = GivenExtractorsPlanner(
            http_session, FakePageSource({url: SINGLE_PAGE}), (StoppingExtractor(cancel), counting)
        )
        result = ScrapeService(planner).run(self._auto_job(url), RecordingObserver(), cancel)
        assert result.status is RunStatus.CANCELLED
        assert result.pages_scraped == 0
        assert result.datasets == ()
        assert counting.calls == 0

    def test_failing_close_is_logged_not_raised(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A source that fails to close leaves the result alone and adds a warning."""
        url = sample_site.url("/only.html")
        source = ClosingFailsPageSource({url: SINGLE_PAGE})
        observer = RecordingObserver()
        result = self._run_fake(http_session, source, self._auto_job(url), observer)
        warnings = observer.messages_at(LogLevel.WARNING)
        assert result.status is RunStatus.COMPLETED
        assert any("did not close cleanly" in text for text in warnings)
        assert source.calls[-1] == "close"

    def test_link_back_to_a_visited_page_completes(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Page B linking back to page A ends the run after two pages, not at the limit."""
        first = sample_site.url("/a.html")
        source = FakePageSource({first: LOOP_PAGE_A, sample_site.url("/b.html"): LOOP_PAGE_B})
        result = self._run_fake(http_session, source, self._auto_job(first, next_page="a.next"))
        assert result.status is RunStatus.COMPLETED
        assert result.pages_scraped == 2
        assert len(source.fetched_urls) == 2

    def test_disallowed_later_page_is_blocked_and_keeps_earlier_data(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Page 2 in the forbidden folder ends ``BLOCKED`` after page 1; page 2 is never asked."""
        observer = RecordingObserver()
        job = self._auto_job(sample_site.url(TRAIL_TO_PRIVATE), next_page="a.next")
        result = self._run(http_session, job, observer)
        assert result.status is RunStatus.BLOCKED
        assert result.pages_scraped == 1
        assert "Headings" in {dataset.name for dataset in result.datasets}
        assert [verdict.allowed for verdict in observer.verdicts] == [True, False]
        assert observer.verdicts[-1].url == sample_site.url(STAFF_PATH)
        assert sample_site.hits == (ROBOTS_PATH, TRAIL_TO_PRIVATE)
        assert observer.entries[-1].level is LogLevel.WARNING

    def test_later_page_redirecting_into_a_disallowed_path_is_blocked(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Page 2 is allowed but redirects into ``/private/``: ``BLOCKED``, staff page unasked."""
        observer = RecordingObserver()
        job = self._auto_job(sample_site.url(TRAIL_TO_REDIRECT), next_page="a.next")
        result = self._run(http_session, job, observer)
        assert result.status is RunStatus.BLOCKED
        assert result.pages_scraped == 1
        assert "Headings" in {dataset.name for dataset in result.datasets}
        assert [verdict.allowed for verdict in observer.verdicts] == [True, True, False]
        assert observer.verdicts[-1].url == sample_site.url(STAFF_PATH)
        assert observer.verdicts[-1].rule == "User-agent: *\nDisallow: /private/"
        assert "redirects to" in result.message
        assert sample_site.hits == (ROBOTS_PATH, TRAIL_TO_REDIRECT, "/redirect/private")
        assert STAFF_PATH not in sample_site.hits

    def test_first_page_redirecting_into_a_disallowed_path_is_blocked(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A start address that redirects into ``/private/`` ends ``BLOCKED`` with nothing read."""
        observer = RecordingObserver()
        job = self._auto_job(sample_site.url("/redirect/private"))
        result = self._run(http_session, job, observer)
        assert result.status is RunStatus.BLOCKED
        assert result.pages_scraped == 0
        assert result.datasets == ()
        assert not observer.verdicts[-1].allowed
        assert sample_site.hits == (ROBOTS_PATH, "/redirect/private")

    @pytest.mark.parametrize(
        "path", ["/listing/../private/staff.html", "/listing/%2e%2e/private/staff.html"]
    )
    def test_dot_segments_into_the_disallowed_folder_are_blocked_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session, path: str
    ) -> None:
        """An address that reaches ``/private/`` through ``..`` is checked as what it reaches."""
        observer = RecordingObserver()
        result = self._run(http_session, self._auto_job(sample_site.url(path)), observer)
        assert result.status is RunStatus.BLOCKED
        assert observer.verdicts[0].url == sample_site.url(STAFF_PATH)
        assert sample_site.hits == (ROBOTS_PATH,)

    def test_redirect_to_another_port_fails_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A first page that redirects to the same host on another port fails before the hop."""
        observer = RecordingObserver()
        url = sample_site.url("/redirect/other-port")
        result = self._run(http_session, self._auto_job(url), observer)
        assert result.status is RunStatus.FAILED
        assert "this run may only use" in result.message
        assert sample_site.hits == (ROBOTS_PATH, "/redirect/other-port")

    def test_merge_past_the_column_limit_fails_and_keeps_earlier_pages(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A page whose table would widen the merged table past the limit ends ``FAILED``."""
        first = sample_site.url("/wide-1.html")
        second = sample_site.url("/wide-2.html")
        source = FakePageSource(
            {first: self._wide_page("a", "wide-2.html"), second: self._wide_page("b", "")}
        )
        observer = RecordingObserver()
        job = self._auto_job(first, next_page="a.next")
        result = self._run_fake(http_session, source, job, observer)
        assert result.status is RunStatus.FAILED
        assert result.pages_scraped == 1
        assert str(MAX_COLUMNS_PER_DATASET) in result.message
        wide = [dataset for dataset in result.datasets if dataset.name == "wide"]
        assert len(wide) == 1
        assert len(wide[0].columns) == WIDE_TABLE_COLUMNS + 1
        assert len(wide[0].rows) == 1
        assert source.fetched_urls == (first, second)
        assert observer.entries[-1].level is LogLevel.ERROR

    def test_page_with_more_tables_than_a_run_holds_completes(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A page of 57 tables keeps every list and the first tables that fit, with a warning.

        The run is not failed: it ends ``COMPLETED`` with its normal message, and the
        observer is given only the datasets that were kept.
        """
        url = sample_site.url("/many-tables.html")
        source = FakePageSource({url: self._tables_page(self._numbered("Table", MANY_TABLES), "")})
        observer = RecordingObserver()
        result = self._run_fake(http_session, source, self._auto_job(url), observer)
        assert result.status is RunStatus.COMPLETED
        assert result.message.startswith("Done: 1 page scraped")
        names = [dataset.name for dataset in result.datasets]
        others = [name for name in names if not name.startswith("Table ")]
        assert set(others) == {"Links", "Headings", "Metadata"}
        kept_tables = MAX_DATASETS - len(others)
        assert len(names) == MAX_DATASETS
        tables = [name for name in names if name.startswith("Table ")]
        assert tables == [f"Table {n}" for n in range(1, kept_tables + 1)]
        warnings = [e.message for e in observer.entries if e.level is LogLevel.WARNING]
        assert warnings == [
            f"Page 1 has {MANY_TABLES} tables; the first {kept_tables} are kept and "
            f"{MANY_TABLES - kept_tables} are left out, because a run holds at most "
            f"{MAX_DATASETS} tables and lists."
        ]
        ((_, shown),) = observer.pages
        assert [dataset.name for dataset in shown] == names

    def test_later_page_tables_fill_held_names_and_new_ones_are_left_out(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Across pages a held table keeps receiving rows; a new one past the limit is left out."""
        first = sample_site.url("/tables-1.html")
        second = sample_site.url("/tables-2.html")
        source = FakePageSource(
            {
                first: self._tables_page(self._numbered("Table", MANY_TABLES), "tables-2.html"),
                second: self._tables_page(SECOND_PAGE_TABLES, ""),
            }
        )
        observer = RecordingObserver()
        job = self._auto_job(first, next_page="a.next")
        result = self._run_fake(http_session, source, job, observer)
        assert result.status is RunStatus.COMPLETED
        assert result.pages_scraped == 2
        assert len(result.datasets) == MAX_DATASETS
        names = {dataset.name for dataset in result.datasets}
        assert not any(name.startswith("Extra") for name in names)
        table_one = next(d for d in result.datasets if d.name == "Table 1")
        assert [row[0] for row in table_one.rows] == [first, second]
        warnings = [e.message for e in observer.entries if e.level is LogLevel.WARNING]
        assert len(warnings) == 2
        assert warnings[1] == (
            "Page 2 has 5 tables; 2 are kept and 3 are left out, because a run holds at "
            f"most {MAX_DATASETS} tables and lists."
        )

    def test_stop_during_a_slow_download_cancels_promptly(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A stop while a page trickles in ends the run ``CANCELLED`` long before the body ends."""
        sample_site.set_trickle_seconds(LONG_TRICKLE_SECONDS)
        cancel = CancelFlag()
        timer = threading.Timer(CANCEL_AFTER_SECONDS, cancel.cancel)
        observer = RecordingObserver()
        started = time.monotonic()
        timer.start()
        try:
            result = self._run(
                http_session, self._auto_job(sample_site.url("/trickle")), observer, cancel
            )
        finally:
            timer.cancel()
        assert time.monotonic() - started < PROMPT_STOP_SECONDS
        assert result.status is RunStatus.CANCELLED
        assert result.pages_scraped == 0
        assert sample_site.hits == (ROBOTS_PATH, "/trickle")
        assert observer.entries[-1].level is LogLevel.WARNING

    @pytest.mark.parametrize("mode", [TrickleMode.HEADER_BYTES, TrickleMode.SILENT])
    def test_stop_while_robots_is_awaited_cancels_promptly(
        self, trickle_server: TrickleServer, http_session: requests.Session, mode: TrickleMode
    ) -> None:
        """Stop while robots.txt trickles or never comes ends ``CANCELLED`` within a second."""
        trickle_server.set_mode(mode)
        result, elapsed = self._run_stopped(
            ScrapeService(
                JobPlanner(http_session, ChromeDriverFactory(), FakeDriverFactory(None))
            ),
            self._auto_job(trickle_server.url("/index.html")),
        )
        assert result.status is RunStatus.CANCELLED
        assert elapsed < PROMPT_CUT_SECONDS
        assert trickle_server.request_lines == ("GET /robots.txt HTTP/1.1",)
        assert trickle_server.wait_for_hangups(1, HANGUP_WAIT_SECONDS)

    def test_stop_while_a_silent_page_is_awaited_cancels_promptly(
        self, trickle_server: TrickleServer, http_session: requests.Session
    ) -> None:
        """Stop while the first page's server says nothing ends ``CANCELLED``, not ``FAILED``."""
        trickle_server.set_mode(TrickleMode.SILENT)
        result, elapsed = self._run_stopped(
            ScrapeService(AllowingRobotsPlanner(http_session)),
            self._auto_job(trickle_server.url("/index.html")),
        )
        assert result.status is RunStatus.CANCELLED
        assert elapsed < PROMPT_CUT_SECONDS
        assert trickle_server.request_lines == ("GET /index.html HTTP/1.1",)
        assert trickle_server.wait_for_hangups(1, HANGUP_WAIT_SECONDS)

    @pytest.mark.parametrize(("path", "link_class", "redirect"), DISGUISED_FORMS)
    def test_disguised_staff_address_is_refused_as_start(
        self,
        sample_site: SampleSite,
        http_session: requests.Session,
        path: str,
        link_class: str,
        redirect: str,
    ) -> None:
        """A start address spelled with an encoded slash or a backslash is refused unasked."""
        result = self._run(http_session, self._auto_job(sample_site.url(path)), RecordingObserver())
        assert result.status is RunStatus.FAILED
        assert AMBIGUOUS_PATH_REFUSAL in result.message
        assert sample_site.hits == ()

    @pytest.mark.parametrize(("path", "link_class", "redirect"), DISGUISED_FORMS)
    def test_disguised_staff_link_is_refused(
        self,
        sample_site: SampleSite,
        http_session: requests.Session,
        path: str,
        link_class: str,
        redirect: str,
    ) -> None:
        """A next link to the staff page in disguise ends the run after page 1, unrequested."""
        job = self._auto_job(sample_site.url(TRAIL_TO_ENCODED), next_page=f"a.{link_class}")
        result = self._run(http_session, job, RecordingObserver())
        assert result.status is RunStatus.FAILED
        assert result.pages_scraped == 1
        assert AMBIGUOUS_PATH_REFUSAL in result.message
        assert sample_site.hits == (ROBOTS_PATH, TRAIL_TO_ENCODED)
        assert not self._reached_staff(sample_site.hits)

    @pytest.mark.parametrize(("path", "link_class", "redirect"), DISGUISED_FORMS)
    def test_redirect_to_disguised_staff_address_is_refused(
        self,
        sample_site: SampleSite,
        http_session: requests.Session,
        path: str,
        link_class: str,
        redirect: str,
    ) -> None:
        """A redirect to the staff page in disguise ends ``FAILED``; the target is never asked."""
        assert DISGUISED_STAFF_REDIRECTS[redirect] == path
        result = self._run(
            http_session, self._auto_job(sample_site.url(redirect)), RecordingObserver()
        )
        assert result.status is RunStatus.FAILED
        assert result.pages_scraped == 0
        assert AMBIGUOUS_PATH_REFUSAL in result.message
        assert sample_site.hits == (ROBOTS_PATH, redirect)
        assert not self._reached_staff(sample_site.hits)

    def _reached_staff(self, hits: tuple[str, ...]) -> bool:
        """Whether any hit, decoded and with backslashes read as slashes, is the staff page."""
        return any(
            posixpath.normpath(unquote(hit).replace("\\", "/")) == STAFF_PATH for hit in hits
        )

    def _run_stopped(self, service: ScrapeService, job: ScrapeJob) -> tuple[ScrapeResult, float]:
        """Run a job and press Stop after ``CANCEL_AFTER_SECONDS``; return it and its time."""
        cancel = CancelFlag()
        timer = threading.Timer(CANCEL_AFTER_SECONDS, cancel.cancel)
        started = time.monotonic()
        timer.start()
        try:
            result = service.run(job, RecordingObserver(), cancel)
        finally:
            timer.cancel()
        return result, time.monotonic() - started

    def _wide_page(self, prefix: str, next_link: str) -> str:
        """A page with one table named ``wide`` of ``WIDE_TABLE_COLUMNS`` named columns."""
        names = range(WIDE_TABLE_COLUMNS)
        header = "".join(f"<th>{prefix}{index}</th>" for index in names)
        cells = "".join(f"<td>{index}</td>" for index in names)
        link = f'<a class="next" href="{next_link}">Next</a>' if next_link else ""
        return (
            f'<html><body><table id="wide"><tr>{header}</tr><tr>{cells}</tr></table>'
            f"{link}</body></html>"
        )

    def _numbered(self, prefix: str, count: int) -> tuple[str, ...]:
        """``count`` names ``<prefix> 1``, ``<prefix> 2``, and so on."""
        return tuple(f"{prefix} {number}" for number in range(1, count + 1))

    def _tables_page(self, captions: tuple[str, ...], next_link: str) -> str:
        """A page with a title, a heading, a link and one small table per caption."""
        tables = "".join(
            f"<table><caption>{caption}</caption><tr><td>{caption}</td></tr></table>"
            for caption in captions
        )
        link = f'<a class="next" href="{next_link}">Next</a>' if next_link else ""
        return (
            "<html><head><title>Many tables</title></head><body><h1>Tables</h1>"
            f'<a href="other.html">Other</a>{link}{tables}</body></html>'
        )

    def _run(
        self,
        session: requests.Session,
        job: ScrapeJob,
        observer: RecordingObserver,
        cancel: CancelFlag | None = None,
    ) -> ScrapeResult:
        """Run a job with the real planner, a fresh flag unless one is given."""
        service = ScrapeService(
            JobPlanner(session, ChromeDriverFactory(), FakeDriverFactory(None))
        )
        return service.run(job, observer, CancelFlag() if cancel is None else cancel)

    def _run_fake(
        self,
        session: requests.Session,
        source: PageSource,
        job: ScrapeJob,
        observer: RecordingObserver | None = None,
    ) -> ScrapeResult:
        """Run a job whose pages come from a given source."""
        service = ScrapeService(FakeSourcePlanner(session, source))
        seen = RecordingObserver() if observer is None else observer
        return service.run(job, seen, CancelFlag())

    def _record_titles(self, result: ScrapeResult) -> int:
        """Number of distinct titles in the ``Records`` dataset, checking every row has one."""
        records = [dataset for dataset in result.datasets if dataset.name == "Records"]
        assert len(records) == 1
        titles = [row[records[0].columns.index("title")] for row in records[0].rows]
        assert all(titles)
        assert len(titles) == len(set(titles))
        return len(titles)

    def _listing_job(
        self,
        sample_site: SampleSite,
        next_page: str = "a.next",
        max_pages: int = MAX_PAGES,
        delay_seconds: float = MIN_DELAY_SECONDS,
        item_selector: str = "article.card",
    ) -> ScrapeJob:
        """A selector-mode job over the listing, starting at its first page."""
        return ScrapeJob(
            start_url=sample_site.url(FIRST_LISTING_PATH),
            fetch_mode=FetchMode.HTTP,
            extract_mode=ExtractMode.SELECTORS,
            auto_kinds=frozenset(),
            item_selector=item_selector,
            fields=LISTING_FIELDS,
            next_page=next_page,
            max_pages=max_pages,
            delay_seconds=delay_seconds,
        )

    def _auto_job(
        self, url: str, next_page: str = "", fetch_mode: FetchMode = FetchMode.HTTP
    ) -> ScrapeJob:
        """An auto-detect job for every kind, starting at ``url``."""
        return ScrapeJob(
            start_url=url,
            fetch_mode=fetch_mode,
            extract_mode=ExtractMode.AUTO,
            auto_kinds=ALL_KINDS,
            item_selector="",
            fields=(),
            next_page=next_page,
            max_pages=MAX_PAGES,
            delay_seconds=MIN_DELAY_SECONDS,
        )
