from typing import Final

from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.models import Dataset, FetchedPage, LogEntry, PreviewFrame, RobotsVerdict
from scrapelab.ui.run.run_signals import RunSignals


class SignalObserver(CrawlObserver):
    """Turns each report from the crawl into the matching Qt signal.

    It is the adapter between the core and Qt: the core only knows ``CrawlObserver``, and
    this class is not a ``QObject``. Its methods are called on the worker thread that runs
    the crawl, or the download of a dataset's files. Emitting a signal is thread-safe and
    returns at once; receivers connected with ``Qt.ConnectionType.QueuedConnection`` run
    later on the window's thread.
    """

    def __init__(self, signals: RunSignals) -> None:
        """Create an observer that emits on the given signals.

        Args:
            signals: The signals of the window the run reports to.
        """
        self._signals: Final[RunSignals] = signals

    def log(self, entry: LogEntry) -> None:
        """Emit ``log_added`` with one line for the activity log.

        Args:
            entry: The line, with its time and severity.
        """
        self._signals.log_added.emit(entry)

    def progress(self, page_number: int, max_pages: int) -> None:
        """Emit ``progress_changed`` with the page now being worked on.

        A download reports through the same method, with the file now being saved and
        the number of files to save.

        Args:
            page_number: Position of the page in the run, starting at 1.
            max_pages: Most pages the run may scrape.
        """
        self._signals.progress_changed.emit(page_number, max_pages)

    def robots_checked(self, verdict: RobotsVerdict) -> None:
        """Emit ``robots_checked`` with the robots.txt answer for an address.

        Args:
            verdict: Whether the address may be requested, and the rule that decided it.
        """
        self._signals.robots_checked.emit(verdict)

    def frame_captured(self, frame: PreviewFrame) -> None:
        """Emit ``frame_captured`` with a new preview picture.

        Args:
            frame: The picture and the page and stage it belongs to.
        """
        self._signals.frame_captured.emit(frame)

    def page_done(self, page: FetchedPage, datasets: tuple[Dataset, ...]) -> None:
        """Emit ``page_scraped`` with a page and what was extracted from it.

        Args:
            page: The page that was scraped.
            datasets: What the extractors found on that page alone, before merging.
        """
        self._signals.page_scraped.emit(page, datasets)

    def sign_in_requested(self, url: str) -> None:
        """Emit ``sign_in_requested`` with the address the user is to sign in on.

        Args:
            url: The address shown in Chrome's window for signing in.
        """
        self._signals.sign_in_requested.emit(url)
