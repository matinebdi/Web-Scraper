import logging
from collections.abc import Mapping
from datetime import datetime
from types import MappingProxyType
from typing import Final

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.crawl.crawl_plan import CrawlPlan
from scrapelab.core.crawl.dataset_merger import DatasetMerger
from scrapelab.core.crawl.job_planner import JobPlanner
from scrapelab.core.crawl.sign_in_gate import SignInGate
from scrapelab.core.errors import (
    FetchError,
    RobotsDisallowedError,
    RobotsUnavailableError,
    RunCancelledError,
    ScraperError,
)
from scrapelab.core.limits import MAX_DATASETS, SIGN_IN_TIMEOUT_SECONDS
from scrapelab.core.models import (
    Dataset,
    DatasetKind,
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
SECONDS_PER_MINUTE: Final[int] = 60
SIGN_IN_WAIT_TEXT: Final[str] = (
    "Waiting for you to sign in at {url} in the Chrome window; press Continue when you are "
    "signed in."
)
SIGN_IN_TIMEOUT_TEXT: Final[str] = "Nobody pressed Continue within {duration}, so the run stopped."
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class ScrapeService:
    """Runs one job as a loop of at most ``max_pages`` pages.

    For each page: stop if the run was cancelled, report progress, ask robots.txt, fetch,
    extract with every extractor (looking at the flag before each one), merge, report
    the page, then ask the paginator for the next address and hold the politeness delay
    before it. The loop is bounded by ``job.max_pages``, which ``ScrapeJob`` keeps at
    most ``MAX_PAGES``. robots.txt is asked about the first address before the page
    source is opened, so a refused or unreadable robots.txt never starts a browser; the
    source is opened only when that answer allows the first page, and then always closed.

    How a run ends:

    - ``COMPLETED``: the paginator finds no next page, or only one already scraped in this
      run; or a page after the first cannot be downloaded (``FetchError``), which is how a
      ``{page}`` pattern normally ends, and is logged as a warning.
    - ``PAGE_LIMIT``: ``max_pages`` pages were scraped and a next page exists.
    - ``CANCELLED``: the flag was raised before a page, between two extractors or during
      the delay, or while robots.txt or a page was being downloaded or loaded
      (``RunCancelledError`` from the robots gate or the page source).
    - ``BLOCKED``: robots.txt refuses the next address, which is then never requested; or
      a redirect leads to an address robots.txt refuses (``RobotsDisallowedError`` from
      the page source), which is then never read. Either way the verdict goes to
      ``CrawlObserver.robots_checked``, on the first page as on any later one.
    - ``FAILED``: the job cannot be planned, the source cannot be opened, robots.txt cannot
      be read, or any other project error (``ScraperError``) happens on the first page; or
      on a later page any project error other than those above and ``FetchError``; or an
      unexpected error that is not a ``ScraperError`` comes from robots.txt, the page
      source, an extractor, the merge or the paginator.

    Reaching ``MAX_DATASETS`` ends nothing: the merger keeps the page's other datasets
    and as many of its tables as still fit, the rest is left out, one warning per page
    says how many, and only the kept datasets go to ``CrawlObserver.page_done``.

    Whatever the ending, the datasets merged so far are kept in the result, a source that
    was opened is closed, and one log line at ``INFO``, ``WARNING`` or ``ERROR`` says how
    it ended. One ``DatasetMerger`` is created per run, and the run's ``CancelFlag`` is
    handed to the planner so the robots gate and the page source can notice Stop as well.

    An error that is not a ``ScraperError`` is a programming error. It still ends the run
    with ``FAILED`` and the data merged so far, so the user keeps what was scraped, and it
    is written with its traceback to Python's ``logging`` (``LOGGER.exception``, logger
    ``scrapelab.core.crawl.scrape_service``). That record is how tests keep such errors
    visible: the test suite fails every test in which this logger records one, unless the
    test declares that it expects it. An unexpected error while the source is closed is
    recorded the same way and added to the activity log as a warning. Errors from
    planning are not caught: planning raises before anything is scraped.

    Signing in: when ``job.sign_in_first`` is set, after robots.txt has allowed the start
    address and the source is open, the service shows the start address in Chrome's window
    (``PageSource.present()``), reports ``CrawlObserver.sign_in_requested()``, logs one
    line, and waits on the run's ``SignInGate`` for at most the sign-in timeout. During that
    wait no command goes to the browser and no picture is taken. Stop ends the run as
    ``CANCELLED``, the time running out as ``FAILED``, and a source without a window as
    ``FAILED`` with its ``BrowserError``. Once the gate opens the loop runs as always: the
    start address is fetched again, now signed in, under the same rules and limits.
    """

    def __init__(
        self, planner: JobPlanner, sign_in_timeout_seconds: float = SIGN_IN_TIMEOUT_SECONDS
    ) -> None:
        """Create the service.

        Args:
            planner: Builds the objects each run needs.
            sign_in_timeout_seconds: Longest wait for the user to sign in, in seconds, from
                0 (excluded) to ``SIGN_IN_TIMEOUT_SECONDS``; tests pass a shorter one.

        Raises:
            ValueError: If ``sign_in_timeout_seconds`` is out of range.
        """
        if not 0 < sign_in_timeout_seconds <= SIGN_IN_TIMEOUT_SECONDS:
            message = f"sign_in_timeout_seconds must be in (0, {SIGN_IN_TIMEOUT_SECONDS}]"
            raise ValueError(f"{message}, got {sign_in_timeout_seconds}")
        self._planner: Final[JobPlanner] = planner
        self._sign_in_timeout_seconds: Final[float] = sign_in_timeout_seconds

    def run(
        self,
        job: ScrapeJob,
        observer: CrawlObserver,
        cancel: CancelFlag,
        sign_in: SignInGate | None = None,
    ) -> ScrapeResult:
        """Run one job to its end and report what happens along the way.

        Args:
            job: What the user asked for.
            observer: Receives the log lines, progress, robots verdicts, preview pictures
                and scraped pages while the run goes on.
            cancel: Ends the run before the next page, between two extractors, during the
                delay, during a download or page load, or while waiting for the user to
                sign in, once raised.
            sign_in: Opened by the user once signed in; required when
                ``job.sign_in_first`` is set, ignored otherwise.

        Returns:
            How the run ended, with everything extracted until then. A failure is
            reported as status ``FAILED`` and a message; no ``ScraperError`` is raised.

        Raises:
            ValueError: If ``job.sign_in_first`` is set and no gate is given.
        """
        if job.sign_in_first and sign_in is None:
            raise ValueError("a job that signs in first needs a SignInGate")
        started_at = self._now()
        merger = DatasetMerger()
        message = f"Starting at {job.start_url}, at most {self._pages(job.max_pages)}."
        self._log(observer, LogLevel.INFO, message)
        try:
            plan = self._planner.plan(job, observer, cancel)
        except ScraperError as error:
            ending = (RunStatus.FAILED, self._sentence(f"The run could not start: {error}"), 0)
        else:
            ending = self._run_plan(job, plan, observer, cancel, merger, sign_in)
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
        sign_in: SignInGate | None,
    ) -> tuple[RunStatus, str, int]:
        """Ask robots.txt about the first address, then open the source, crawl and close it.

        Returns:
            The ending status, the message for the user and the number of pages scraped.
        """
        if cancel.is_cancelled:
            return RunStatus.CANCELLED, self._cancelled_message(0, merger), 0
        observer.progress(1, job.max_pages)
        try:
            first = self._verdict(plan, job.start_url, observer)
        except ScraperError as error:
            return self._failure(error, 1, 0, observer, merger)
        except Exception as error:  # noqa: BLE001 - the last line: keep the run's result
            return self._crash(error, 1, 0, merger)
        if not first.allowed:
            return RunStatus.BLOCKED, self._blocked_message(first), 0
        try:
            return self._open_and_crawl(job, plan, observer, cancel, merger, first, sign_in)
        finally:
            self._close(plan.source, observer)

    def _open_and_crawl(
        self,
        job: ScrapeJob,
        plan: CrawlPlan,
        observer: CrawlObserver,
        cancel: CancelFlag,
        merger: DatasetMerger,
        first: RobotsVerdict,
        sign_in: SignInGate | None,
    ) -> tuple[RunStatus, str, int]:
        """Open the page source, wait for the user to sign in if asked, then crawl.

        The caller closes the source.

        Returns:
            The ending status, the message for the user and the number of pages scraped.
        """
        try:
            plan.source.open()
        except ScraperError as error:
            message = self._sentence(f"The page source could not be started: {error}")
            return RunStatus.FAILED, message, 0
        except Exception as error:  # noqa: BLE001 - the last line: keep the run's result
            return self._crash(error, 1, 0, merger)
        if sign_in is not None and job.sign_in_first:
            ending = self._sign_in(job.start_url, plan.source, observer, cancel, sign_in, merger)
            if ending is not None:
                return ending
        return self._crawl(job, plan, observer, cancel, merger, first)

    def _sign_in(
        self,
        url: str,
        source: PageSource,
        observer: CrawlObserver,
        cancel: CancelFlag,
        gate: SignInGate,
        merger: DatasetMerger,
    ) -> tuple[RunStatus, str, int] | None:
        """Show the start address for signing in and wait until the user says they are done.

        Returns:
            None when the gate opened and the run goes on; otherwise how the run ends:
            ``CANCELLED`` after Stop, ``FAILED`` when the time ran out, the source has no
            window or the address is refused.
        """
        try:
            source.present(url)
            observer.sign_in_requested(url)
            self._log(observer, LogLevel.INFO, SIGN_IN_WAIT_TEXT.format(url=url))
            opened = gate.wait(cancel, self._sign_in_timeout_seconds)
        except ScraperError as error:
            return self._failure(error, 1, 0, observer, merger)
        except Exception as error:  # noqa: BLE001 - the last line: keep the run's result
            return self._crash(error, 1, 0, merger)
        if opened:
            return None
        duration = self._duration(self._sign_in_timeout_seconds)
        return RunStatus.FAILED, SIGN_IN_TIMEOUT_TEXT.format(duration=duration), 0

    def _duration(self, seconds: float) -> str:
        """A time in words, in whole minutes when it is, such as ``10 minutes`` or ``0.2 s``."""
        if seconds >= SECONDS_PER_MINUTE and seconds % SECONDS_PER_MINUTE == 0:
            minutes = round(seconds / SECONDS_PER_MINUTE)
            return "1 minute" if minutes == 1 else f"{minutes} minutes"
        return f"{seconds:g} seconds"

    def _verdict(self, plan: CrawlPlan, url: str, observer: CrawlObserver) -> RobotsVerdict:
        """Ask robots.txt about an address and report the answer.

        Raises:
            ScraperError: If robots.txt cannot be read, the run is stopped meanwhile, or
                the policy refuses the address.
        """
        verdict = plan.robots.check(url)
        observer.robots_checked(verdict)
        return verdict

    def _crawl(
        self,
        job: ScrapeJob,
        plan: CrawlPlan,
        observer: CrawlObserver,
        cancel: CancelFlag,
        merger: DatasetMerger,
        first: RobotsVerdict,
    ) -> tuple[RunStatus, str, int]:
        """Walk the pages, at most ``job.max_pages`` of them.

        The first page was already put to robots.txt, which allowed ``first``; every
        later page is asked about here.

        Returns:
            The ending status, the message for the user and the number of pages scraped.
        """
        url = job.start_url
        visited: set[str] = set()
        for page_number in range(1, job.max_pages + 1):
            scraped = page_number - 1
            if page_number > 1 and cancel.is_cancelled:
                return RunStatus.CANCELLED, self._cancelled_message(scraped, merger), scraped
            try:
                verdict = first
                if page_number > 1:
                    verdict = self._next_verdict(plan, url, page_number, job, observer)
                if not verdict.allowed:
                    return RunStatus.BLOCKED, self._blocked_message(verdict), scraped
                page = self._scrape(plan, verdict.url, page_number, observer, merger, cancel)
                scraped = page_number
                next_url = plan.paginator.next_url(page)
            except ScraperError as error:
                return self._failure(error, page_number, scraped, observer, merger)
            except Exception as error:  # noqa: BLE001 - the last line: keep the run's result
                return self._crash(error, page_number, scraped, merger)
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

    def _next_verdict(
        self, plan: CrawlPlan, url: str, page_number: int, job: ScrapeJob, observer: CrawlObserver
    ) -> RobotsVerdict:
        """Report the progress to a later page, then ask robots.txt about it.

        Raises:
            ScraperError: If robots.txt cannot be read, the run is stopped meanwhile, or
                the policy refuses the address.
        """
        observer.progress(page_number, job.max_pages)
        return self._verdict(plan, url, observer)

    def _scrape(
        self,
        plan: CrawlPlan,
        url: str,
        page_number: int,
        observer: CrawlObserver,
        merger: DatasetMerger,
        cancel: CancelFlag,
    ) -> FetchedPage:
        """Fetch one page, extract it with every extractor, merge and report it.

        Raises:
            ScraperError: If the page cannot be fetched or extracted, or the merged data
                would pass a declared limit on rows or columns; nothing of the page is
                kept then. Datasets past ``MAX_DATASETS`` are not an error: they are left
                out with one warning, and the page's other datasets are kept.
            RunCancelledError: If the run's flag is raised before an extractor runs;
                nothing of the page is kept then.
        """
        page = plan.source.fetch(url, page_number)
        datasets: list[Dataset] = []
        for extractor in plan.extractors:
            if cancel.is_cancelled:
                raise RunCancelledError(f"the run was stopped while page {page_number} was read")
            datasets.extend(extractor.extract(page))
        found = tuple(datasets)
        left_out = merger.add(found)
        if left_out:
            warning = self._left_out_message(page_number, found, left_out)
            self._log(observer, LogLevel.WARNING, warning)
        dropped = {id(dataset) for dataset in left_out}
        kept = tuple(dataset for dataset in found if id(dataset) not in dropped)
        observer.page_done(page, kept)
        rows = sum(len(dataset.rows) for dataset in kept)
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

    def _crash(
        self, error: Exception, page_number: int, scraped: int, merger: DatasetMerger
    ) -> tuple[RunStatus, str, int]:
        """End the run after an error that is not a ``ScraperError``, keeping what was merged.

        The error and its traceback are written with ``LOGGER.exception``, so a programming
        error stays visible although the run ends normally.

        Returns:
            ``FAILED``, a message that names the kind of error, and the pages scraped.
        """
        LOGGER.exception("unexpected error on page %d of a run", page_number, exc_info=error)
        text = (
            f"The run stopped at page {page_number} because of an unexpected error in the "
            f"program ({type(error).__name__}); {self._rows(merger.row_count)} were kept"
        )
        return RunStatus.FAILED, self._sentence(text), scraped

    def _close(self, source: PageSource, observer: CrawlObserver) -> None:
        """Close the page source, logging a failure instead of raising it over the result.

        An error that is not a ``ScraperError`` or ``OSError`` is also written with its
        traceback by ``LOGGER.exception``.
        """
        try:
            source.close()
        except (ScraperError, OSError) as error:
            message = self._sentence(f"The page source did not close cleanly: {error}")
            self._log(observer, LogLevel.WARNING, message)
        except Exception as error:  # noqa: BLE001 - the last line: keep the run's result
            LOGGER.exception("unexpected error while the page source was closed")
            message = self._sentence(f"The page source did not close cleanly: {error!r}")
            self._log(observer, LogLevel.WARNING, message)

    def _left_out_message(
        self, page_number: int, found: tuple[Dataset, ...], left_out: tuple[Dataset, ...]
    ) -> str:
        """The warning for a page whose new datasets did not all fit under ``MAX_DATASETS``.

        Such as ``Page 1 has 57 tables; the first 35 are kept and 22 are left out, because
        a run holds at most 40 tables and lists.``
        """
        reason = f"because a run holds at most {MAX_DATASETS} tables and lists"
        tables = [dataset for dataset in found if dataset.kind is DatasetKind.TABLE]
        dropped = {id(dataset) for dataset in left_out}
        kept = [id(dataset) not in dropped for dataset in tables]
        others = [dataset.name for dataset in left_out if dataset.kind is not DatasetKind.TABLE]
        lists = f"the list {others[0]} is" if len(others) == 1 else ""
        if len(others) > 1:
            lists = f"the lists {', '.join(others[:-1])} and {others[-1]} are"
        if all(kept):
            return f"On page {page_number}, {lists} left out, {reason}."
        count = "1 table" if len(tables) == 1 else f"{len(tables)} tables"
        text = f"Page {page_number} has {count}; {self._kept_tables(kept)}"
        if others:
            text = f"{text}, and {lists} left out too"
        return f"{text}, {reason}."

    def _kept_tables(self, kept: list[bool]) -> str:
        """How many of a page's tables were kept and left out, such as ``the first 3 are kept``.

        Args:
            kept: For each table of the page in order, whether it was kept; at least one
                was left out.
        """
        held = sum(kept)
        dropped = len(kept) - held
        out = "1 is left out" if dropped == 1 else f"{dropped} are left out"
        if held == 0:
            return "none is kept" if dropped == 1 else f"none is kept and all {out}"
        if not all(kept[:held]):
            return f"{held} {'is' if held == 1 else 'are'} kept and {out}"
        first = "the first is" if held == 1 else f"the first {held} are"
        return f"{first} kept and {out}"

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
