import sys
from typing import Final, TextIO

from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.models import Dataset, FetchedPage, LogEntry, PreviewFrame, RobotsVerdict

TIME_FORMAT: Final[str] = "%H:%M:%S"
LEVEL_WIDTH: Final[int] = 7
RULE_LINE_SEPARATOR: Final[str] = "; "


class ConsoleObserver(CrawlObserver):
    """Prints what a run reports as lines of text, one line per report.

    Log lines start with their local time and severity. Preview pictures are not printed;
    their number is added to the line of the page they belong to. Each line is flushed at
    once, so a console shows the run as it happens.
    """

    def __init__(self, stream: TextIO | None = None) -> None:
        """Create an observer that writes to a text stream.

        Args:
            stream: Where the lines go; None means standard output as it is when the
                observer is created.
        """
        self._stream: Final[TextIO] = sys.stdout if stream is None else stream
        self._frames_since_page: int = 0

    def log(self, entry: LogEntry) -> None:
        """Print one activity log line with its time and severity.

        Args:
            entry: The line, with its time and severity.
        """
        stamp = entry.at.strftime(TIME_FORMAT)
        self._print(f"{stamp} {entry.level.name:<{LEVEL_WIDTH}} {entry.message}")

    def progress(self, page_number: int, max_pages: int) -> None:
        """Print which page the run is working on.

        Args:
            page_number: Position of the page in the run, starting at 1.
            max_pages: Most pages the run may scrape.
        """
        self._print(f"Page {page_number} of at most {max_pages}")

    def robots_checked(self, verdict: RobotsVerdict) -> None:
        """Print the robots.txt answer for an address, with the rule that decided it.

        Args:
            verdict: Whether the address may be requested, and the rule that decided it.
        """
        answer = "allows" if verdict.allowed else "BLOCKS"
        rule = verdict.rule.replace("\n", RULE_LINE_SEPARATOR) or "no rule matches"
        self._print(f"robots.txt {answer} {verdict.url} ({rule}; read from {verdict.robots_url})")

    def frame_captured(self, frame: PreviewFrame) -> None:
        """Count one preview picture; the count is printed with its page.

        Args:
            frame: The picture and the page and stage it belongs to.
        """
        self._frames_since_page += 1

    def page_done(self, page: FetchedPage, datasets: tuple[Dataset, ...]) -> None:
        """Print a scraped page's address, size and what was found on it.

        Args:
            page: The page that was scraped.
            datasets: What the extractors found on that page alone.
        """
        rows = sum(len(dataset.rows) for dataset in datasets)
        line = (
            f"Page {page.page_number} scraped: {page.url} (HTTP {page.status_code}, "
            f"{self._count(len(page.html), 'character')}, "
            f"{self._count(len(datasets), 'dataset')}, {self._count(rows, 'row')}"
        )
        if self._frames_since_page:
            line += f", {self._count(self._frames_since_page, 'preview picture')}"
        self._frames_since_page = 0
        self._print(line + ")")

    def sign_in_requested(self, url: str) -> None:
        """Print that the run waits for the user to sign in.

        Args:
            url: The address shown in Chrome's window for signing in.
        """
        self._print(f"Waiting for you to sign in at {url} in the Chrome window")

    def _count(self, number: int, noun: str) -> str:
        """A number with its noun, plural unless the number is 1, such as ``2 rows``."""
        return f"{number} {noun}" if number == 1 else f"{number} {noun}s"

    def _print(self, line: str) -> None:
        """Write one line and flush it, so it appears at once."""
        print(line, file=self._stream, flush=True)
