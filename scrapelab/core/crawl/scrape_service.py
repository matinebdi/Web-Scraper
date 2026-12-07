from collections.abc import Mapping
from datetime import datetime
from types import MappingProxyType
from typing import Final

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.crawl.crawl_plan import CrawlPlan
from scrapelab.core.crawl.dataset_merger import DatasetMerger
from scrapelab.core.crawl.job_planner import JobPlanner
from scrapelab.core.errors import (
    FetchError,
    RobotsDisallowedError,
    RobotsUnavailableError,
    RunCancelledError,
    ScraperError,
)
from scrapelab.core.models import (
    Dataset,
    FetchedPage,
    LogEntry,
    LogLevel,
    RobotsVerdict,
    RunStatus,
    ScrapeJob,
    ScrapeResult,
)
from scrapelab.core.sources.page_source import PageSource

ENDING_LEVELS: Final[Mapping[RunStatus, LogLevel]] = MappingProxyType(
    {
        RunStatus.COMPLETED: LogLevel.INFO,
        RunStatus.PAGE_LIMIT: LogLevel.WARNING,
        RunStatus.CANCELLED: LogLevel.WARNING,
        RunStatus.BLOCKED: LogLevel.WARNING,
        RunStatus.FAILED: LogLevel.ERROR,
    }
)
SENTENCE_ENDINGS: Final[tuple[str, ...]] = (".", "!", "?")
RULE_LINE_SEPARATOR: Final[str] = "; "


class ScrapeService:
    """Runs one job as a loop of at most ``max_pages`` pages.

    For each page: stop if the run was cancelled, report progress, ask robots.txt, fetch,
    extract with every extractor, merge, report the page, then ask the paginator for the
    next address and hold the politeness delay before it. The loop is bounded by
    ``job.max_pages``, which ``ScrapeJob`` keeps at most ``MAX_PAGES``.

    How a run ends:

    - ``COMPLETED``: the paginator finds no next page, or only one already scraped in this
      run; or a page after the first cannot be downloaded (``FetchError``), which is how a
      ``{page}`` pattern normally ends, and is logged as a warning.
    - ``PAGE_LIMIT``: ``max_pages`` pages were scraped and a next page exists.
    - ``CANCELLED``: the flag was raised before a page or during the delay, or while a
      page was being downloaded or loaded (``RunCancelledError`` from the page source).
    - ``BLOCKED``: robots.txt refuses the next address, which is then never requested; or
      a redirect leads to an address robots.txt refuses (``RobotsDisallowedError`` from
      the page source), which is then never read. Either way the verdict goes to
      ``CrawlObserver.robots_checked``, on the first page as on any later one.
    - ``FAILED``: the job cannot be planned, the source cannot be opened, robots.txt cannot
      be read, or any other project error (``ScraperError``) happens on the first page; or
      on a later page any project error other than those above and ``FetchError``.

    Whatever the ending, the datasets merged so far are kept in the result, the source is
    closed, and one log line at ``INFO``, ``WARNING`` or ``ERROR`` says how it ended. One
    ``DatasetMerger`` is created per run, and the run's ``CancelFlag`` is handed to the
    planner so the page source can notice Stop as well. Errors that are not
    ``ScraperError`` are programming errors and are not caught.
    """

    def __init__(self, planner: JobPlanner) -> None:
        """Create the service.

        Args:
            planner: Builds the objects each run needs.
        """
        self._planner: Final[JobPlanner] = planner

    def run(self, job: ScrapeJob, observer: CrawlObserver, cancel: CancelFlag) -> ScrapeResult:
        """Run one job to its end and report what happens along the way.

        Args:
            job: What the user asked for.
            observer: Receives the log lines, progress, robots verdicts, preview pictures
                and scraped pages while the run goes on.
            cancel: Ends the run before the next page, during the delay, or during a
                download or page load, once raised.

        Returns:
            How the run ended, with everything extracted until then. A failure is
            reported as status ``FAILED`` and a message; no ``ScraperError`` is raised.
        """
        started_at = self._now()
        merger = DatasetMerger()
        message = f"Starting at {job.start_url}, at most {self._pages(job.max_pages)}."
        self._log(observer, LogLevel.INFO, message)
        try:
            plan = self._planner.plan(job, observer, cancel)
        except ScraperError as error:
            ending = (RunStatus.FAILED, self._sentence(f"The run could not start: {error}"), 0)
        else:
            ending = self._run_plan(job, plan, observer, cancel, merger)
        status, message, pages_scraped = ending
        self._log(observer, ENDING_LEVELS[status], message)
        return ScrapeResult(
            job=job,
            status=status,
            datasets=merger.merged(),
            pages_scraped=pages_scraped,
            message=message,
            started_at=started_at,
            finished_at=max(started_at, self._now()),
        )

    def _run_plan(
        self,
        job: ScrapeJob,
        plan: CrawlPlan,
        observer: CrawlObserver,
        cancel: CancelFlag,
        merger: DatasetMerger,
    ) -> tuple[RunStatus, str, int]:
        """Open the source, crawl, and close the source whatever happens.

        Returns:
            The ending status, the message for the user and the number of pages scraped.
        """
        try:
            try:
                plan.source.open()
            except ScraperError as error:
                message = self._sentence(f"The page source could not be started: {error}")
                return RunStatus.FAILED, message, 0
            return self._crawl(job, plan, observer, cancel, merger)
        finally:
            self._close(plan.source, observer)

    def _crawl(
        self,
        job: ScrapeJob,
        plan: CrawlPlan,
        observer: CrawlObserver,
        cancel: CancelFlag,
        merger: DatasetMerger,
    ) -> tuple[RunStatus, str, int]:
        """Walk the pages, at most ``job.max_pages`` of them.

        Returns:
            The ending status, the message for the user and the number of pages scraped.
        """
        url = job.start_url
        visited: set[str] = set()
        for page_number in range(1, job.max_pages + 1):
            scraped = page_number - 1
            if cancel.is_cancelled:
                return RunStatus.CANCELLED, self._cancelled_message(scraped, merger), scraped
            observer.progress(page_number, job.max_pages)
            try:
                verdict = plan.robots.check(url)
                observer.robots_checked(verdict)
                if not verdict.allowed:
                    return RunStatus.BLOCKED, self._blocked_message(verdict), scraped
                page = self._scrape(plan, verdict.url, page_number, observer, merger)
                scraped = page_number
                next_url = plan.paginator.next_url(page)
            except ScraperError as error:
                return self._failure(error, page_number, scraped, observer, merger)
            visited.update((verdict.url, page.url))
            if next_url is None or next_url in visited:
                return RunStatus.COMPLETED, self._completed_message(scraped, merger), scraped
            if page_number < job.max_pages and cancel.wait(job.delay_seconds):
                return RunStatus.CANCELLED, self._cancelled_message(scraped, merger), scraped
            url = next_url
        message = (
            f"Stopped at the limit of {self._pages(job.max_pages)} with "
            f"{self._rows(merger.row_count)}; the listing goes on beyond it."
        )
        return RunStatus.PAGE_LIMIT, message, job.max_pages

    def _scrape(
        self,
        plan: CrawlPlan,
        url: str,
        page_number: int,
        observer: CrawlObserver,
        merger: DatasetMerger,
    ) -> FetchedPage:
        """Fetch one page, extract it with every extractor, merge and report it.

        Raises:
            ScraperError: If the page cannot be fetched or extracted, or the merged data
                would pass a declared limit; nothing of the page is kept then.
        """
        page = plan.source.fetch(url, page_number)
        datasets: list[Dataset] = []
        for extractor in plan.extractors:
            datasets.extend(extractor.extract(page))
        found = tuple(datasets)
        merger.add(found)
        observer.page_done(page, found)
        rows = sum(len(dataset.rows) for dataset in found)
        message = f"Page {page_number} scraped: {page.url} gave {self._rows(rows)}."
        self._log(observer, LogLevel.INFO, message)
        return page

    def _failure(
        self,
        error: ScraperError,
        page_number: int,
        scraped: int,
        observer: CrawlObserver,
        merger: DatasetMerger,
    ) -> tuple[RunStatus, str, int]:
        """Decide how an error on one page ends the run.

        Returns:
            ``BLOCKED`` when a redirect led to an address robots.txt refuses, whose verdict
            is reported first; ``CANCELLED`` when the user stopped the run during a
            download or a page load; ``COMPLETED`` when a page after the first could not
            be downloaded, which ends the listing there; ``FAILED`` for every other error.
        """
        if isinstance(error, RobotsDisallowedError):
            observer.robots_checked(error.verdict)
            return RunStatus.BLOCKED, self._redirect_blocked_message(page_number, error), scraped
        if isinstance(error, RunCancelledError):
            return RunStatus.CANCELLED, self._cancelled_message(scraped, merger), scraped
        if page_number > 1 and isinstance(error, FetchError):
            warning = f"Page {page_number} could not be downloaded, so the listing ends there"
            self._log(observer, LogLevel.WARNING, self._sentence(f"{warning}: {error}"))
            message = (
                f"The listing ended after {self._pages(scraped)} because the next page "
                "could not be downloaded."
            )
            return RunStatus.COMPLETED, message, scraped
        if isinstance(error, RobotsUnavailableError):
            text = f"The site's robots.txt could not be read, so no page was requested: {error}"
            return RunStatus.FAILED, self._sentence(text), scraped
        text = f"The run stopped at page {page_number}: {error}"
        return RunStatus.FAILED, self._sentence(text), scraped

    def _close(self, source: PageSource, observer: CrawlObserver) -> None:
        """Close the page source, logging a failure instead of raising it over the result."""
        try:
            source.close()
        except (ScraperError, OSError) as error:
            message = self._sentence(f"The page source did not close cleanly: {error}")
            self._log(observer, LogLevel.WARNING, message)

    def _completed_message(self, scraped: int, merger: DatasetMerger) -> str:
        """The message for a listing that has no further page."""
        return f"Done: {self._pages(scraped)} scraped with {self._rows(merger.row_count)}."

    def _cancelled_message(self, scraped: int, merger: DatasetMerger) -> str:
        """The message for a run the user stopped."""
        found = self._rows(merger.row_count)
        return f"Stopped on request after {self._pages(scraped)} with {found}."

    def _blocked_message(self, verdict: RobotsVerdict) -> str:
        """The message for an address robots.txt refuses, naming the address and the rule."""
        rule = verdict.rule.replace("\n", RULE_LINE_SEPARATOR) or "no rule was shown"
        return f"The site's robots.txt does not allow {verdict.url} to be scraped ({rule})."

    def _redirect_blocked_message(self, page_number: int, error: RobotsDisallowedError) -> str:
        """The message for a redirect into an address robots.txt refuses."""
        verdict = error.verdict
        rule = verdict.rule.replace("\n", RULE_LINE_SEPARATOR) or "no rule was shown"
        return (
            f"Page {page_number} redirects to {verdict.url}, which the site's robots.txt "
            f"does not allow to be scraped ({rule})."
        )

    def _log(self, observer: CrawlObserver, level: LogLevel, message: str) -> None:
        """Send one line to the activity log, stamped with the local time."""
        observer.log(LogEntry(self._now(), level, message))

    def _now(self) -> datetime:
        """The current local time, with its time zone."""
        return datetime.now().astimezone()

    def _pages(self, count: int) -> str:
        """A number of pages in words, such as ``1 page`` or ``3 pages``."""
        return f"{count} page" if count == 1 else f"{count} pages"

    def _rows(self, count: int) -> str:
        """A number of rows in words, such as ``1 row`` or ``12 rows``."""
        return f"{count} row" if count == 1 else f"{count} rows"

    def _sentence(self, text: str) -> str:
        """End a text with a full stop unless it already ends a sentence."""
        trimmed = text.rstrip()
        return trimmed if trimmed.endswith(SENTENCE_ENDINGS) else f"{trimmed}."
