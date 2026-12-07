import sys
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final, TextIO

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.console_observer import ConsoleObserver
from scrapelab.core.crawl.scrape_service import ScrapeService
from scrapelab.core.errors import ScraperError, UrlNotAllowedError
from scrapelab.core.limits import DEFAULT_DELAY_SECONDS, MAX_PAGES
from scrapelab.core.models import (
    DatasetKind,
    ExtractMode,
    FetchMode,
    RunStatus,
    ScrapeJob,
    ScrapeResult,
)
from scrapelab.core.paginators.next_link_paginator import NextLinkPaginator
from scrapelab.core.paginators.url_pattern_paginator import PAGE_PLACEHOLDER, UrlPatternPaginator
from scrapelab.core.policy.url_policy import UrlPolicy

CONSOLE_PAGES: Final[int] = 1
NO_NEXT_PAGE: Final[str] = ""
CONSOLE_KINDS: Final[frozenset[DatasetKind]] = frozenset(
    {
        DatasetKind.TABLE,
        DatasetKind.LINKS,
        DatasetKind.IMAGES,
        DatasetKind.HEADINGS,
        DatasetKind.METADATA,
        DatasetKind.JSON_LD,
    }
)
EXIT_COMPLETED: Final[int] = 0
EXIT_FAILED: Final[int] = 1
EXIT_BAD_INPUT: Final[int] = 2
EXIT_BLOCKED: Final[int] = 3
EXIT_CANCELLED: Final[int] = 4
EXIT_PAGE_LIMIT: Final[int] = 5
EXIT_CODES: Final[Mapping[RunStatus, int]] = MappingProxyType(
    {
        RunStatus.COMPLETED: EXIT_COMPLETED,
        RunStatus.FAILED: EXIT_FAILED,
        RunStatus.BLOCKED: EXIT_BLOCKED,
        RunStatus.CANCELLED: EXIT_CANCELLED,
        RunStatus.PAGE_LIMIT: EXIT_PAGE_LIMIT,
    }
)


class ConsoleApp:
    """Runs an auto-detect job from the command line and prints what it found.

    The job loads its pages with plain HTTP, detects every auto kind (tables, links,
    images, headings, metadata and JSON-LD) and waits the default politeness delay
    between pages. By default it scrapes ``CONSOLE_PAGES`` page (one); a caller can ask
    for up to ``MAX_PAGES`` and give the next page as a CSS selector of the next-page link
    or as an address pattern containing ``{page}``, exactly as in the window. While it
    runs, the ``ConsoleObserver`` prints the robots.txt verdicts with their rules and each
    page's address and size; afterwards this class prints one summary line per dataset
    and the run's closing message.

    Exit codes: ``EXIT_COMPLETED`` (0) when the run completed, ``EXIT_FAILED`` (1),
    ``EXIT_BLOCKED`` (3), ``EXIT_CANCELLED`` (4) or ``EXIT_PAGE_LIMIT`` (5) otherwise, and
    ``EXIT_BAD_INPUT`` (2) when no job could be built from the input: an empty address, a
    page count outside 1 to ``MAX_PAGES``, or a next-page value that is blank, not valid
    CSS, or a pattern the run's policy refuses. Nothing is requested then.
    """

    def __init__(
        self, service: ScrapeService, observer: ConsoleObserver, stream: TextIO | None = None
    ) -> None:
        """Create the console front end.

        Args:
            service: Runs the job.
            observer: Prints what the run reports while it goes on.
            stream: Where the summary lines go; None means standard output as it is when
                the application is created. Pass the observer's stream too, so the lines
                stay in order.
        """
        self._service: Final[ScrapeService] = service
        self._observer: Final[ConsoleObserver] = observer
        self._stream: Final[TextIO] = sys.stdout if stream is None else stream

    def run(
        self, url: str, max_pages: int = CONSOLE_PAGES, next_page: str = NO_NEXT_PAGE
    ) -> int:
        """Scrape up to ``max_pages`` pages and print the verdicts, pages and datasets.

        Args:
            url: Address of the first page, as the user typed it.
            max_pages: Most pages to scrape, from 1 to ``MAX_PAGES``.
            next_page: How the next page is found: empty for none, an address pattern
                when it contains ``{page}``, otherwise a CSS selector of the next-page link.

        Returns:
            The process exit code: 0 only when the run completed, otherwise the code of
            its status, or ``EXIT_BAD_INPUT`` when the input cannot make a job.
        """
        try:
            job = self._job(url, max_pages, next_page)
        except ValueError as error:
            self._print(f"Cannot scrape {url!r}: {error}")
            return EXIT_BAD_INPUT
        result = self._service.run(job, self._observer, CancelFlag())
        self._print_summary(result)
        return EXIT_CODES[result.status]

    def _job(self, url: str, max_pages: int, next_page: str) -> ScrapeJob:
        """Build the plain-HTTP, auto-detect job for an address.

        Raises:
            ValueError: If the address is blank, ``max_pages`` is out of range, or the
                next-page value cannot be used.
        """
        address = url.strip()
        if not address:
            raise ValueError("the address is empty")
        if not 1 <= max_pages <= MAX_PAGES:
            raise ValueError(f"the page count must be between 1 and {MAX_PAGES}, got {max_pages}")
        self._check_next_page(address, next_page)
        return ScrapeJob(
            start_url=address,
            fetch_mode=FetchMode.HTTP,
            extract_mode=ExtractMode.AUTO,
            auto_kinds=CONSOLE_KINDS,
            item_selector="",
            fields=(),
            next_page=next_page.strip(),
            max_pages=max_pages,
            delay_seconds=DEFAULT_DELAY_SECONDS,
        )

    def _check_next_page(self, address: str, next_page: str) -> None:
        """Refuse a next-page value the run could not use, before anything is requested.

        The value is tried the way the planner will use it: a ``{page}`` pattern must
        number its pages on the start address's site, anything else must be valid CSS.
        When the start address itself is refused, the run reports that, so nothing is
        checked here.

        Raises:
            ValueError: If the value is blank but not empty, or cannot be used.
        """
        if next_page == NO_NEXT_PAGE:
            return
        value = next_page.strip()
        if not value:
            raise ValueError("the next-page value is blank")
        try:
            policy = UrlPolicy(address)
        except UrlNotAllowedError:
            return
        try:
            if PAGE_PLACEHOLDER in value:
                UrlPatternPaginator(value, policy)
            else:
                NextLinkPaginator(value, policy)
        except (ValueError, ScraperError) as error:
            raise ValueError(f"the next-page value {value!r} cannot be used: {error}") from error

    def _print_summary(self, result: ScrapeResult) -> None:
        """Print one line per dataset, then the status and message of the run."""
        self._print(f"Datasets found: {len(result.datasets)}")
        for dataset in result.datasets:
            rows = self._count(len(dataset.rows), "row")
            columns = self._count(len(dataset.columns), "column")
            line = f"  {dataset.name} [{dataset.kind.value}]: {rows}, {columns}"
            self._print(f"{line} ({', '.join(dataset.columns)})")
        self._print(f"Result: {result.status.name} - {result.message}")

    def _count(self, number: int, noun: str) -> str:
        """A number with its noun, plural unless the number is 1, such as ``3 columns``."""
        return f"{number} {noun}" if number == 1 else f"{number} {noun}s"

    def _print(self, line: str) -> None:
        """Write one line and flush it, so it appears at once."""
        print(line, file=self._stream, flush=True)
