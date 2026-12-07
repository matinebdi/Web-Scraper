import sys
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final, TextIO

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.console_observer import ConsoleObserver
from scrapelab.core.crawl.scrape_service import ScrapeService
from scrapelab.core.limits import DEFAULT_DELAY_SECONDS
from scrapelab.core.models import (
    DatasetKind,
    ExtractMode,
    FetchMode,
    RunStatus,
    ScrapeJob,
    ScrapeResult,
)

CONSOLE_PAGES: Final[int] = 1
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
    """Runs a one-page auto-detect job from the command line and prints what it found.

    The job loads the page with plain HTTP, detects every auto kind (tables, links, images,
    headings, metadata and JSON-LD) and waits the default politeness delay. While it runs,
    the ``ConsoleObserver`` prints the robots.txt verdict with its rule and the page's
    address and size; afterwards this class prints one summary line per dataset and the
    run's closing message.

    Exit codes: ``EXIT_COMPLETED`` (0) when the run completed, ``EXIT_FAILED`` (1),
    ``EXIT_BLOCKED`` (3), ``EXIT_CANCELLED`` (4) or ``EXIT_PAGE_LIMIT`` (5) otherwise, and
    ``EXIT_BAD_INPUT`` (2) when no job could be built from the input.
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

    def run(self, url: str) -> int:
        """Scrape one page and print the verdict, the page and a summary of each dataset.

        Args:
            url: Address of the page, as the user typed it.

        Returns:
            The process exit code: 0 only when the run completed, otherwise the code of
            its status, or ``EXIT_BAD_INPUT`` when the input cannot make a job.
        """
        try:
            job = self._job(url)
        except ValueError as error:
            self._print(f"Cannot scrape {url!r}: {error}")
            return EXIT_BAD_INPUT
        result = self._service.run(job, self._observer, CancelFlag())
        self._print_summary(result)
        return EXIT_CODES[result.status]

    def _job(self, url: str) -> ScrapeJob:
        """Build the one-page, plain-HTTP, auto-detect job for an address.

        Raises:
            ValueError: If the address is blank, or the job's settings are out of range.
        """
        address = url.strip()
        if not address:
            raise ValueError("the address is empty")
        return ScrapeJob(
            start_url=address,
            fetch_mode=FetchMode.HTTP,
            extract_mode=ExtractMode.AUTO,
            auto_kinds=CONSOLE_KINDS,
            item_selector="",
            fields=(),
            next_page="",
            max_pages=CONSOLE_PAGES,
            delay_seconds=DEFAULT_DELAY_SECONDS,
        )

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
