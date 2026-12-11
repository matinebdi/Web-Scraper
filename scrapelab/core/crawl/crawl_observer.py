from abc import ABC, abstractmethod

from scrapelab.core.models import Dataset, FetchedPage, LogEntry, PreviewFrame, RobotsVerdict


class CrawlObserver(ABC):
    """Base class for what a run reports while it is going.

    Every method is called on the thread that runs the crawl and must return quickly.
    """

    @abstractmethod
    def log(self, entry: LogEntry) -> None:
        """Receive one line for the activity log.

        Args:
            entry: The line, with its time and severity.
        """

    @abstractmethod
    def progress(self, page_number: int, max_pages: int) -> None:
        """Receive the page now being worked on.

        Args:
            page_number: Position of the page in the run, starting at 1.
            max_pages: Most pages the run may scrape.
        """

    @abstractmethod
    def robots_checked(self, verdict: RobotsVerdict) -> None:
        """Receive the robots.txt answer for an address.

        Args:
            verdict: Whether the address may be requested, and the rule that decided it.
        """

    @abstractmethod
    def frame_captured(self, frame: PreviewFrame) -> None:
        """Receive a new preview picture as soon as it is taken.

        Args:
            frame: The picture and the page and stage it belongs to.
        """

    @abstractmethod
    def page_done(self, page: FetchedPage, datasets: tuple[Dataset, ...]) -> None:
        """Receive a page and what was extracted from it.

        Args:
            page: The page that was scraped.
            datasets: What the extractors found on that page alone, before merging.
        """

    def sign_in_requested(self, url: str) -> None:  # noqa: B027 - optional report, empty by default
        """Receive that the run waits for the user to sign in on this address.

        Does nothing unless a subclass overrides it, so observers written before signing in
        existed keep working.

        Args:
            url: The address shown in Chrome's window for signing in.
        """
