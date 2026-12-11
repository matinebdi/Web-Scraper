from typing import Final

from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.models import (
    Dataset,
    FetchedPage,
    LogEntry,
    LogLevel,
    PreviewFrame,
    RobotsVerdict,
)

MAX_RECORDED_EVENTS: Final[int] = 10_000
LOG_EVENT: Final[str] = "log"
PROGRESS_EVENT: Final[str] = "progress"
ROBOTS_EVENT: Final[str] = "robots"
FRAME_EVENT: Final[str] = "frame"
PAGE_EVENT: Final[str] = "page"
SIGN_IN_EVENT: Final[str] = "sign_in"


class RecordingObserver(CrawlObserver):
    """Keeps every report of a run so a test can read it afterwards.

    Attributes:
        events: The name of every report in arrival order: ``"log"``, ``"progress"``,
            ``"robots"``, ``"frame"``, ``"page"`` or ``"sign_in"``.
        entries: Every log entry, oldest first.
        messages: The text of every log entry, oldest first.
        progress_calls: Every ``(page_number, max_pages)`` pair, oldest first.
        verdicts: Every robots.txt verdict, oldest first.
        frames: Every preview picture, oldest first.
        pages: Every page with the datasets extracted from it, oldest first.
        sign_in_urls: Every address the run asked the user to sign in on, oldest first.
    """

    def __init__(self) -> None:
        """Create an observer that has seen nothing yet."""
        self._events: Final[list[str]] = []
        self._entries: Final[list[LogEntry]] = []
        self._progress_calls: Final[list[tuple[int, int]]] = []
        self._verdicts: Final[list[RobotsVerdict]] = []
        self._frames: Final[list[PreviewFrame]] = []
        self._pages: Final[list[tuple[FetchedPage, tuple[Dataset, ...]]]] = []
        self._sign_in_urls: Final[list[str]] = []

    @property
    def sign_in_urls(self) -> tuple[str, ...]:
        """Every address the run asked the user to sign in on, oldest first."""
        return tuple(self._sign_in_urls)

    @property
    def events(self) -> tuple[str, ...]:
        """The name of every report in arrival order."""
        return tuple(self._events)

    @property
    def entries(self) -> tuple[LogEntry, ...]:
        """Every log entry, oldest first."""
        return tuple(self._entries)

    @property
    def messages(self) -> tuple[str, ...]:
        """The text of every log entry, oldest first."""
        return tuple(entry.message for entry in self._entries)

    @property
    def progress_calls(self) -> tuple[tuple[int, int], ...]:
        """Every ``(page_number, max_pages)`` pair, oldest first."""
        return tuple(self._progress_calls)

    @property
    def verdicts(self) -> tuple[RobotsVerdict, ...]:
        """Every robots.txt verdict, oldest first."""
        return tuple(self._verdicts)

    @property
    def frames(self) -> tuple[PreviewFrame, ...]:
        """Every preview picture, oldest first."""
        return tuple(self._frames)

    @property
    def pages(self) -> tuple[tuple[FetchedPage, tuple[Dataset, ...]], ...]:
        """Every page with the datasets extracted from it, oldest first."""
        return tuple(self._pages)

    def messages_at(self, level: LogLevel) -> tuple[str, ...]:
        """List the log messages of one severity.

        Args:
            level: Severity to keep.

        Returns:
            The text of every log entry at that level, oldest first.
        """
        return tuple(entry.message for entry in self._entries if entry.level is level)

    def log(self, entry: LogEntry) -> None:
        """Keep one log entry.

        Args:
            entry: The line, with its time and severity.
        """
        self._record(LOG_EVENT)
        self._entries.append(entry)

    def progress(self, page_number: int, max_pages: int) -> None:
        """Keep one progress report.

        Args:
            page_number: Position of the page in the run, starting at 1.
            max_pages: Most pages the run may scrape.
        """
        self._record(PROGRESS_EVENT)
        self._progress_calls.append((page_number, max_pages))

    def robots_checked(self, verdict: RobotsVerdict) -> None:
        """Keep one robots.txt verdict.

        Args:
            verdict: Whether the address may be requested, and the rule that decided it.
        """
        self._record(ROBOTS_EVENT)
        self._verdicts.append(verdict)

    def frame_captured(self, frame: PreviewFrame) -> None:
        """Keep one preview picture.

        Args:
            frame: The picture and the page and stage it belongs to.
        """
        self._record(FRAME_EVENT)
        self._frames.append(frame)

    def page_done(self, page: FetchedPage, datasets: tuple[Dataset, ...]) -> None:
        """Keep one page and what was extracted from it.

        Args:
            page: The page that was scraped.
            datasets: What the extractors found on that page alone.
        """
        self._record(PAGE_EVENT)
        self._pages.append((page, datasets))

    def sign_in_requested(self, url: str) -> None:
        """Keep the address the run waits on for the user to sign in.

        Args:
            url: The address shown for signing in.
        """
        self._record(SIGN_IN_EVENT)
        self._sign_in_urls.append(url)

    def _record(self, event: str) -> None:
        """Note one report, refusing to grow past ``MAX_RECORDED_EVENTS``.

        Raises:
            OverflowError: If more than ``MAX_RECORDED_EVENTS`` reports arrived.
        """
        if len(self._events) >= MAX_RECORDED_EVENTS:
            raise OverflowError(f"more than {MAX_RECORDED_EVENTS} reports recorded")
        self._events.append(event)
