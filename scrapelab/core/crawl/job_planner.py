from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

import requests

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.crawl.crawl_plan import CrawlPlan
from scrapelab.core.errors import ExtractionError
from scrapelab.core.extractors.extractor import Extractor
from scrapelab.core.extractors.heading_extractor import HeadingExtractor
from scrapelab.core.extractors.image_extractor import ImageExtractor
from scrapelab.core.extractors.json_ld_extractor import JsonLdExtractor
from scrapelab.core.extractors.link_extractor import LinkExtractor
from scrapelab.core.extractors.metadata_extractor import MetadataExtractor
from scrapelab.core.extractors.selector_extractor import SelectorExtractor
from scrapelab.core.extractors.table_extractor import TableExtractor
from scrapelab.core.models import DatasetKind, ExtractMode, FetchMode, ScrapeJob
from scrapelab.core.paginators.next_link_paginator import NextLinkPaginator
from scrapelab.core.paginators.no_paginator import NoPaginator
from scrapelab.core.paginators.paginator import Paginator
from scrapelab.core.paginators.url_pattern_paginator import PAGE_PLACEHOLDER, UrlPatternPaginator
from scrapelab.core.policy.robots_gate import RobotsGate
from scrapelab.core.policy.robots_rule_finder import RobotsRuleFinder
from scrapelab.core.policy.url_policy import UrlPolicy
from scrapelab.core.sources.browser_page_source import BrowserPageSource
from scrapelab.core.sources.driver_factory import DriverFactory
from scrapelab.core.sources.frame_recorder import FrameRecorder
from scrapelab.core.sources.http_page_source import HttpPageSource
from scrapelab.core.sources.page_source import PageSource

AUTO_EXTRACTORS: Final[Mapping[DatasetKind, type[Extractor]]] = MappingProxyType(
    {
        DatasetKind.TABLE: TableExtractor,
        DatasetKind.LINKS: LinkExtractor,
        DatasetKind.IMAGES: ImageExtractor,
        DatasetKind.HEADINGS: HeadingExtractor,
        DatasetKind.METADATA: MetadataExtractor,
        DatasetKind.JSON_LD: JsonLdExtractor,
    }
)
HIGHLIGHT_SELECTORS: Final[Mapping[DatasetKind, str]] = MappingProxyType(
    {
        DatasetKind.TABLE: "table",
        DatasetKind.LINKS: "a[href]",
        DatasetKind.IMAGES: "img",
        DatasetKind.HEADINGS: "h1, h2, h3, h4, h5, h6",
    }
)


class JobPlanner:
    """Builds the policy, robots gate, page source, extractors and paginator a job asks for.

    The planner itself holds only what every run shares: the HTTP session and the two ways a
    browser is started, hidden for ``FetchMode.BROWSER`` and with its window on the screen
    for ``FetchMode.BROWSER_WINDOW``. Both browser modes take preview pictures. Everything
    it builds belongs to one run.

    In auto mode the extractors are created in the fixed order of ``AUTO_EXTRACTORS``
    (tables, links, images, headings, metadata, JSON-LD), one for each kind the job lists;
    ``RECORDS`` has no detector and is ignored there. In the browser preview the elements
    of the chosen kinds are outlined with the selectors of ``HIGHLIGHT_SELECTORS``; metadata
    and JSON-LD are not visible, so nothing is outlined for them. In selector mode the one
    extractor is a ``SelectorExtractor`` and its item selector is what is outlined.

    The next page is found by a ``NoPaginator`` when ``next_page`` is empty, by a
    ``UrlPatternPaginator`` when it contains ``{page}``, and by a ``NextLinkPaginator``
    otherwise.

    The page source gets the run's robots gate, so it can ask about every redirect or the
    address a browser page ended on, and the run's ``CancelFlag``, so Stop also ends a
    download or a page load that is under way. The robots gate gets the same flag, so
    Stop also ends a robots.txt download that is under way.
    """

    def __init__(
        self,
        session: requests.Session,
        driver_factory: DriverFactory,
        window_driver_factory: DriverFactory,
    ) -> None:
        """Create a planner.

        Args:
            session: HTTP session every run downloads robots.txt and pages with; owned and
                closed by the caller.
            driver_factory: Starts the hidden browser for runs in ``FetchMode.BROWSER``.
            window_driver_factory: Starts the browser whose window is on the screen, for
                runs in ``FetchMode.BROWSER_WINDOW``.
        """
        self._session: Final[requests.Session] = session
        self._driver_factory: Final[DriverFactory] = driver_factory
        self._window_driver_factory: Final[DriverFactory] = window_driver_factory

    def plan(self, job: ScrapeJob, observer: CrawlObserver, cancel: CancelFlag) -> CrawlPlan:
        """Build the objects for one run of a job; nothing is requested yet.

        Args:
            job: What the user asked for.
            observer: Receives the preview pictures of a browser run.
            cancel: The run's stop request, handed to the robots gate and the page source.

        Returns:
            The run's robots gate, unopened page source, extractors and paginator.

        Raises:
            UrlNotAllowedError: If the start address is refused by the policy, or a
                ``{page}`` pattern builds addresses the policy refuses.
            ExtractionError: If the item selector, a field selector or the next-page
                selector is not valid CSS, a field is named ``page_url``, or the
                ``{page}`` pattern cannot number its pages.
        """
        policy = UrlPolicy(job.start_url)
        robots = RobotsGate(self._session, policy, RobotsRuleFinder(), cancel)
        extractors = self._extractors(job)
        paginator = self._paginator(job.next_page, policy)
        source = self._source(job, policy, robots, observer, cancel)
        return CrawlPlan(robots=robots, source=source, extractors=extractors, paginator=paginator)

    def _extractors(self, job: ScrapeJob) -> tuple[Extractor, ...]:
        """Create the extractors the job's mode and kinds ask for.

        Raises:
            ExtractionError: If a selector of a selector-mode job is not valid CSS.
        """
        if job.extract_mode is ExtractMode.SELECTORS:
            return (SelectorExtractor(job.item_selector, job.fields),)
        return tuple(
            extractor() for kind, extractor in AUTO_EXTRACTORS.items() if kind in job.auto_kinds
        )

    def _highlight_selectors(self, job: ScrapeJob) -> tuple[str, ...]:
        """The CSS selectors of what the job extracts, to outline in the preview."""
        if job.extract_mode is ExtractMode.SELECTORS:
            return (job.item_selector.strip(),)
        return tuple(
            selector for kind, selector in HIGHLIGHT_SELECTORS.items() if kind in job.auto_kinds
        )

    def _paginator(self, next_page: str, policy: UrlPolicy) -> Paginator:
        """Create the paginator ``next_page`` describes.

        Raises:
            ExtractionError: If a next-page selector is not valid CSS, or a ``{page}``
                pattern holds the placeholder more than once or only in its fragment.
            UrlNotAllowedError: If a ``{page}`` pattern builds addresses the policy refuses.
        """
        pattern = next_page.strip()
        if not pattern:
            return NoPaginator()
        if PAGE_PLACEHOLDER not in pattern:
            return NextLinkPaginator(pattern, policy)
        try:
            return UrlPatternPaginator(pattern, policy)
        except ValueError as error:
            message = f"the next-page pattern {pattern!r} cannot be used: {error}"
            raise ExtractionError(message) from error

    def _source(
        self,
        job: ScrapeJob,
        policy: UrlPolicy,
        robots: RobotsGate,
        observer: CrawlObserver,
        cancel: CancelFlag,
    ) -> PageSource:
        """Create the page source for the job's fetch mode, not opened yet.

        Raises:
            ValueError: If the job's fetch mode is one this planner does not know, a
                programming error.
        """
        if job.fetch_mode is FetchMode.HTTP:
            return HttpPageSource(self._session, policy, robots, cancel)
        if job.fetch_mode is FetchMode.BROWSER:
            factory = self._driver_factory
        elif job.fetch_mode is FetchMode.BROWSER_WINDOW:
            factory = self._window_driver_factory
        else:
            raise ValueError(f"unknown fetch mode: {job.fetch_mode!r}")
        recorder = FrameRecorder(observer, self._highlight_selectors(job), policy)
        return BrowserPageSource(factory, policy, robots, recorder, cancel)
