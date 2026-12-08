from typing import Final

import pytest
import requests

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.job_planner import JobPlanner
from scrapelab.core.errors import (
    ExtractionError,
    RobotsDisallowedError,
    RunCancelledError,
    UrlNotAllowedError,
)
from scrapelab.core.extractors.heading_extractor import HeadingExtractor
from scrapelab.core.extractors.image_extractor import ImageExtractor
from scrapelab.core.extractors.json_ld_extractor import JsonLdExtractor
from scrapelab.core.extractors.link_extractor import LinkExtractor
from scrapelab.core.extractors.metadata_extractor import MetadataExtractor
from scrapelab.core.extractors.selector_extractor import SelectorExtractor
from scrapelab.core.extractors.table_extractor import TableExtractor
from scrapelab.core.limits import MIN_DELAY_SECONDS
from scrapelab.core.models import (
    DatasetKind,
    ExtractMode,
    FetchMode,
    FieldSpec,
    FrameStage,
    ScrapeJob,
)
from scrapelab.core.paginators.next_link_paginator import NextLinkPaginator
from scrapelab.core.paginators.no_paginator import NoPaginator
from scrapelab.core.paginators.url_pattern_paginator import UrlPatternPaginator
from scrapelab.core.sources.browser_page_source import BrowserPageSource
from scrapelab.core.sources.http_page_source import HttpPageSource
from scrapelab.core.sources.page_source import PageSource
from tests.support.fake_driver_factory import FakeDriverFactory
from tests.support.fake_web_driver import FakeWebDriver
from tests.support.recording_observer import RecordingObserver
from tests.support.sample_site import SampleSite

START_URL: Final[str] = "https://example.com/catalogue/page-1.html"
ALL_KINDS: Final[frozenset[DatasetKind]] = frozenset(DatasetKind) - {DatasetKind.RECORDS}
TITLE_FIELD: Final[FieldSpec] = FieldSpec("title", "h2.title", "")
OUTLINE_SCRIPT_MARK: Final[str] = "querySelectorAll"
AT_BOTTOM_SCRIPT_MARK: Final[str] = "scrollHeight"
DOCUMENT_URL_SCRIPT_MARK: Final[str] = "document.URL"


class OutlineRecordingDriver(FakeWebDriver):
    """A browser stand-in that also answers the scan scripts and keeps what was outlined.

    Attributes:
        outlined: The selector list of every outline script, oldest first.
    """

    def __init__(self) -> None:
        """Create a stand-in whose pages are complete and fit in one window."""
        super().__init__()
        self._outlined: list[tuple[str, ...]] = []

    @property
    def outlined(self) -> tuple[tuple[str, ...], ...]:
        """The selector list of every outline script, oldest first."""
        return tuple(self._outlined)

    def execute_script(self, script: str, *args: object) -> object:
        """Answer the address, bottom-of-page and outline scripts; defer the rest.

        Args:
            script: The JavaScript the caller would run.
            *args: Its arguments; the first one of an outline script is the selector list.

        Returns:
            What a real browser would answer for a short, loaded page.
        """
        if DOCUMENT_URL_SCRIPT_MARK in script:
            return self.current_url
        if AT_BOTTOM_SCRIPT_MARK in script:
            return True
        if OUTLINE_SCRIPT_MARK in script:
            selectors = args[0]
            assert isinstance(selectors, list)
            self._outlined.append(tuple(str(selector) for selector in selectors))
            return {"count": 0, "invalid": []}
        return super().execute_script(script, *args)


class TestJobPlanner:
    """Behaviour of JobPlanner: what it builds for each kind of job."""

    def test_auto_mode_builds_every_extractor_in_the_fixed_order(
        self, http_session: requests.Session
    ) -> None:
        """All six kinds give six extractors: tables, links, images, headings, metadata, JSON-LD."""
        plan = self._planner(http_session).plan(self._job(), RecordingObserver(), CancelFlag())
        assert [type(extractor) for extractor in plan.extractors] == [
            TableExtractor,
            LinkExtractor,
            ImageExtractor,
            HeadingExtractor,
            MetadataExtractor,
            JsonLdExtractor,
        ]

    def test_auto_mode_builds_only_the_chosen_kinds(self, http_session: requests.Session) -> None:
        """Two kinds give two extractors, still in the fixed order."""
        job = self._job(auto_kinds=frozenset({DatasetKind.JSON_LD, DatasetKind.LINKS}))
        plan = self._planner(http_session).plan(job, RecordingObserver(), CancelFlag())
        assert [type(extractor) for extractor in plan.extractors] == [
            LinkExtractor,
            JsonLdExtractor,
        ]

    def test_selector_mode_builds_one_selector_extractor(
        self, http_session: requests.Session
    ) -> None:
        """Selector mode ignores the auto kinds and builds one ``SelectorExtractor``."""
        job = self._selector_job()
        plan = self._planner(http_session).plan(job, RecordingObserver(), CancelFlag())
        assert len(plan.extractors) == 1
        assert isinstance(plan.extractors[0], SelectorExtractor)

    def test_invalid_item_selector_raises_extraction_error(
        self, http_session: requests.Session
    ) -> None:
        """A selector that is not CSS is refused while planning."""
        with pytest.raises(ExtractionError, match="not valid CSS"):
            self._planner(http_session).plan(
                self._selector_job(item_selector="article[["), RecordingObserver(), CancelFlag()
            )

    def test_refused_start_address_raises_url_not_allowed(
        self, http_session: requests.Session
    ) -> None:
        """A start address that is not http or https is refused by the policy."""
        with pytest.raises(UrlNotAllowedError):
            self._planner(http_session).plan(
                self._job(start_url="ftp://example.com/"), RecordingObserver(), CancelFlag()
            )

    def test_paginator_follows_the_next_page_setting(self, http_session: requests.Session) -> None:
        """Empty gives no paginator, a selector a link paginator, ``{page}`` a pattern one."""
        planner = self._planner(http_session)
        pattern = "https://example.com/catalogue/page-{page}.html"
        empty = planner.plan(self._job(next_page="  "), RecordingObserver(), CancelFlag())
        link = planner.plan(self._job(next_page="a.next"), RecordingObserver(), CancelFlag())
        numbered = planner.plan(self._job(next_page=pattern), RecordingObserver(), CancelFlag())
        assert isinstance(empty.paginator, NoPaginator)
        assert isinstance(link.paginator, NextLinkPaginator)
        assert isinstance(numbered.paginator, UrlPatternPaginator)

    def test_unusable_pattern_raises_extraction_error(
        self, http_session: requests.Session
    ) -> None:
        """A pattern holding ``{page}`` twice is refused as an unusable next-page setting."""
        pattern = "https://example.com/{page}/page-{page}.html"
        job = self._job(next_page=pattern)
        with pytest.raises(ExtractionError, match="next-page pattern"):
            self._planner(http_session).plan(job, RecordingObserver(), CancelFlag())

    def test_pattern_for_another_site_raises_url_not_allowed(
        self, http_session: requests.Session
    ) -> None:
        """A pattern on another host is refused before the run starts."""
        pattern = "https://other.example.org/page-{page}.html"
        job = self._job(next_page=pattern)
        with pytest.raises(UrlNotAllowedError):
            self._planner(http_session).plan(job, RecordingObserver(), CancelFlag())

    def test_fetch_mode_chooses_the_page_source(self, http_session: requests.Session) -> None:
        """HTTP mode gives an ``HttpPageSource``, both browser modes a ``BrowserPageSource``."""
        planner = self._planner(http_session)
        http_plan = planner.plan(self._job(), RecordingObserver(), CancelFlag())
        browser_job = self._job(fetch_mode=FetchMode.BROWSER)
        browser_plan = planner.plan(browser_job, RecordingObserver(), CancelFlag())
        window_job = self._job(fetch_mode=FetchMode.BROWSER_WINDOW)
        window_plan = planner.plan(window_job, RecordingObserver(), CancelFlag())
        assert isinstance(http_plan.source, HttpPageSource)
        assert isinstance(browser_plan.source, BrowserPageSource)
        assert isinstance(window_plan.source, BrowserPageSource)

    def test_browser_mode_starts_the_hidden_browser(
        self, http_session: requests.Session
    ) -> None:
        """A ``BROWSER`` job's source starts its browser with the first factory only."""
        hidden = FakeDriverFactory(OutlineRecordingDriver())
        window = FakeDriverFactory(OutlineRecordingDriver())
        planner = JobPlanner(http_session, hidden, window)
        job = self._job(fetch_mode=FetchMode.BROWSER)
        self._load_once(planner.plan(job, RecordingObserver(), CancelFlag()).source)
        assert (hidden.create_count, window.create_count) == (1, 0)

    def test_window_mode_starts_the_visible_browser_and_takes_pictures(
        self, http_session: requests.Session
    ) -> None:
        """A ``BROWSER_WINDOW`` job's source uses the second factory and still sends frames."""
        hidden = FakeDriverFactory(OutlineRecordingDriver())
        window_driver = OutlineRecordingDriver()
        window = FakeDriverFactory(window_driver)
        observer = RecordingObserver()
        planner = JobPlanner(http_session, hidden, window)
        job = self._job(fetch_mode=FetchMode.BROWSER_WINDOW)
        self._load_once(planner.plan(job, observer, CancelFlag()).source)
        assert (hidden.create_count, window.create_count) == (0, 1)
        assert window_driver.outlined == (("table", "a[href]", "img", "h1, h2, h3, h4, h5, h6"),)
        assert FrameStage.MATCHED in {frame.stage for frame in observer.frames}

    def test_planning_requests_nothing(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Building a plan downloads neither robots.txt nor the start page."""
        job = self._job(start_url=sample_site.url("/listing/page-1.html"), next_page="a.next")
        self._planner(http_session).plan(job, RecordingObserver(), CancelFlag())
        assert sample_site.hits == ()

    def test_browser_preview_outlines_the_chosen_kinds(
        self, http_session: requests.Session
    ) -> None:
        """Auto mode outlines the natural selector of each visible kind, in the fixed order."""
        driver = OutlineRecordingDriver()
        observer = RecordingObserver()
        job = self._job(fetch_mode=FetchMode.BROWSER)
        planner = JobPlanner(http_session, FakeDriverFactory(driver), FakeDriverFactory(None))
        plan = planner.plan(job, observer, CancelFlag())
        self._load_once(plan.source)
        assert driver.outlined == (("table", "a[href]", "img", "h1, h2, h3, h4, h5, h6"),)
        assert FrameStage.MATCHED in {frame.stage for frame in observer.frames}

    def test_browser_preview_outlines_the_item_selector(
        self, http_session: requests.Session
    ) -> None:
        """Selector mode outlines the item selector and nothing else."""
        driver = OutlineRecordingDriver()
        job = self._selector_job(fetch_mode=FetchMode.BROWSER)
        planner = JobPlanner(http_session, FakeDriverFactory(driver), FakeDriverFactory(None))
        plan = planner.plan(job, RecordingObserver(), CancelFlag())
        self._load_once(plan.source)
        assert driver.outlined == (("article.card",),)

    def test_browser_preview_outlines_nothing_for_invisible_kinds(
        self, http_session: requests.Session
    ) -> None:
        """Metadata and JSON-LD have nothing on screen to outline."""
        driver = OutlineRecordingDriver()
        kinds = frozenset({DatasetKind.METADATA, DatasetKind.JSON_LD})
        job = self._job(fetch_mode=FetchMode.BROWSER, auto_kinds=kinds)
        planner = JobPlanner(http_session, FakeDriverFactory(driver), FakeDriverFactory(None))
        plan = planner.plan(job, RecordingObserver(), CancelFlag())
        self._load_once(plan.source)
        assert driver.outlined == ((),)

    def test_http_source_shares_the_plan_robots_gate_and_the_stop_flag(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """The source asks redirects of the plan's gate, so robots.txt is read once."""
        job = self._job(start_url=sample_site.url("/redirect/private"))
        plan = self._planner(http_session).plan(job, RecordingObserver(), CancelFlag())
        assert plan.robots.check(sample_site.url("/redirect/private")).allowed
        plan.source.open()
        with pytest.raises(RobotsDisallowedError):
            plan.source.fetch(sample_site.url("/redirect/private"), 1)
        assert sample_site.hits == ("/robots.txt", "/redirect/private")

    def test_http_source_stops_on_the_run_flag(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A raised flag given to the planner stops the source before it requests anything."""
        cancel = CancelFlag()
        job = self._job(start_url=sample_site.url("/index.html"))
        plan = self._planner(http_session).plan(job, RecordingObserver(), cancel)
        cancel.cancel()
        plan.source.open()
        with pytest.raises(RunCancelledError):
            plan.source.fetch(sample_site.url("/index.html"), 1)
        assert sample_site.hits == ()

    def test_robots_gate_stops_on_the_run_flag(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A raised flag given to the planner stops the gate before robots.txt is requested."""
        cancel = CancelFlag()
        job = self._job(start_url=sample_site.url("/index.html"))
        plan = self._planner(http_session).plan(job, RecordingObserver(), cancel)
        cancel.cancel()
        with pytest.raises(RunCancelledError):
            plan.robots.check(sample_site.url("/index.html"))
        assert sample_site.hits == ()

    def _load_once(self, source: PageSource) -> None:
        """Open a browser source, load the start page once and close it again."""
        assert isinstance(source, BrowserPageSource)
        source.open()
        try:
            source.fetch(START_URL, 1)
        finally:
            source.close()

    def _planner(self, session: requests.Session) -> JobPlanner:
        """A planner whose browsers can never start, for tests that only build plans."""
        return JobPlanner(session, FakeDriverFactory(None), FakeDriverFactory(None))

    def _job(
        self,
        start_url: str = START_URL,
        fetch_mode: FetchMode = FetchMode.HTTP,
        auto_kinds: frozenset[DatasetKind] = ALL_KINDS,
        next_page: str = "",
    ) -> ScrapeJob:
        """An auto-detect job with the given settings."""
        return ScrapeJob(
            start_url=start_url,
            fetch_mode=fetch_mode,
            extract_mode=ExtractMode.AUTO,
            auto_kinds=auto_kinds,
            item_selector="",
            fields=(),
            next_page=next_page,
            max_pages=1,
            delay_seconds=MIN_DELAY_SECONDS,
        )

    def _selector_job(
        self, item_selector: str = "article.card", fetch_mode: FetchMode = FetchMode.HTTP
    ) -> ScrapeJob:
        """A selector-mode job that still lists every auto kind, to show they are ignored."""
        return ScrapeJob(
            start_url=START_URL,
            fetch_mode=fetch_mode,
            extract_mode=ExtractMode.SELECTORS,
            auto_kinds=ALL_KINDS,
            item_selector=item_selector,
            fields=(TITLE_FIELD,),
            next_page="",
            max_pages=1,
            delay_seconds=MIN_DELAY_SECONDS,
        )
