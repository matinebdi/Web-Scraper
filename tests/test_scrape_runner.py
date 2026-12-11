import logging
import time
from collections.abc import Iterator
from typing import Final

import pytest
import requests
from PySide6.QtCore import QObject, Qt, QThread
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.crawl.job_planner import JobPlanner
from scrapelab.core.crawl.scrape_service import ScrapeService
from scrapelab.core.crawl.sign_in_gate import SignInGate
from scrapelab.core.errors import RunInProgressError
from scrapelab.core.limits import MIN_DELAY_SECONDS
from scrapelab.core.models import (
    Dataset,
    DatasetKind,
    ExtractMode,
    FetchedPage,
    FetchMode,
    FieldSpec,
    LogEntry,
    PreviewFrame,
    RobotsVerdict,
    RunStatus,
    ScrapeJob,
    ScrapeResult,
)
from scrapelab.ui.run.run_signals import RunSignals
from scrapelab.ui.run.scrape_runner import ScrapeRunner
from scrapelab.ui.run.signal_observer import SignalObserver
from tests.support.fake_driver_factory import FakeDriverFactory
from tests.support.sample_site import SampleSite

RUN_TIMEOUT_MS: Final[int] = 10_000
PROMPT_STOP_TIMEOUT_MS: Final[int] = 3_000
THREAD_EXIT_TIMEOUT_MS: Final[int] = 5_000
SETTLE_MS: Final[int] = 100
LONG_DELAY_SECONDS: Final[float] = 30.0
PROMPT_STOP_SECONDS: Final[float] = 3.0
LISTING_PATH: Final[str] = "/listing/page-1.html"
HOME_PATH: Final[str] = "/index.html"
RUNNER_LOGGER: Final[str] = "scrapelab.ui.run.scrape_runner"
BUG_TEXT: Final[str] = "a bug in the service"
LISTING_FIELDS: Final[tuple[FieldSpec, ...]] = (FieldSpec("title", "h2.title", ""),)
LOG_EVENT: Final[str] = "log"
PROGRESS_EVENT: Final[str] = "progress"
ROBOTS_EVENT: Final[str] = "robots"
FRAME_EVENT: Final[str] = "frame"
PAGE_EVENT: Final[str] = "page"
COMPLETED_EVENT: Final[str] = "completed"
FAILED_EVENT: Final[str] = "failed"


class FailsOnceService(ScrapeService):
    """A service whose first run fails with a programming error, like a bug escaping it."""

    def __init__(self, planner: JobPlanner) -> None:
        """Create a service that will fail once.

        Args:
            planner: Builds the objects each later run needs.
        """
        super().__init__(planner)
        self._failures_left: int = 1

    def run(
        self,
        job: ScrapeJob,
        observer: CrawlObserver,
        cancel: CancelFlag,
        sign_in: SignInGate | None = None,
    ) -> ScrapeResult:
        """Fail the first time, then run the job like the real service.

        Args:
            job: What the test asks for.
            observer: Receives the reports of a real run.
            cancel: Ends a real run early.
            sign_in: Passed on to the real service.

        Returns:
            The result of the real service, from the second call on.

        Raises:
            KeyError: On the first call.
        """
        if self._failures_left > 0:
            self._failures_left -= 1
            raise KeyError(BUG_TEXT)
        return super().run(job, observer, cancel, sign_in)


class RunRecorder(QObject):
    """Records, on the thread it is delivered on, everything a run's signals carry.

    Every signal is connected with a queued connection, as the window connects them.

    Attributes:
        events: The name of every delivery in arrival order.
        results: Every result delivered by ``run_completed``.
        failures: Every text delivered by ``run_failed``.
        on_app_thread: Whether every delivery ran on the application's thread.
    """

    def __init__(self, signals: RunSignals, app: QApplication) -> None:
        """Create a recorder listening to every signal of a run.

        Args:
            signals: The signals to listen to.
            app: The application whose thread deliveries are compared with.
        """
        super().__init__()
        self._app: Final[QApplication] = app
        self.events: list[str] = []
        self.results: list[ScrapeResult] = []
        self.failures: list[str] = []
        self.on_app_thread: bool = True
        queued = Qt.ConnectionType.QueuedConnection
        signals.log_added.connect(self.on_log, queued)
        signals.progress_changed.connect(self.on_progress, queued)
        signals.robots_checked.connect(self.on_robots, queued)
        signals.frame_captured.connect(self.on_frame, queued)
        signals.page_scraped.connect(self.on_page, queued)
        signals.run_completed.connect(self.on_completed, queued)
        signals.run_failed.connect(self.on_failed, queued)

    def on_log(self, entry: LogEntry) -> None:
        """Record a log line.

        Args:
            entry: The line.
        """
        self._record(LOG_EVENT)

    def on_progress(self, page_number: int, max_pages: int) -> None:
        """Record a progress report.

        Args:
            page_number: Page now being worked on.
            max_pages: Most pages the run may scrape.
        """
        self._record(PROGRESS_EVENT)

    def on_robots(self, verdict: RobotsVerdict) -> None:
        """Record a robots.txt verdict.

        Args:
            verdict: The verdict.
        """
        self._record(ROBOTS_EVENT)

    def on_frame(self, frame: PreviewFrame) -> None:
        """Record a preview picture.

        Args:
            frame: The picture.
        """
        self._record(FRAME_EVENT)

    def on_page(self, page: FetchedPage, datasets: tuple[Dataset, ...]) -> None:
        """Record a scraped page.

        Args:
            page: The page.
            datasets: What was extracted from it.
        """
        self._record(PAGE_EVENT)

    def on_completed(self, result: ScrapeResult) -> None:
        """Record the end of a run.

        Args:
            result: How the run ended.
        """
        self._record(COMPLETED_EVENT)
        self.results.append(result)

    def on_failed(self, text: str) -> None:
        """Record a run that ended with an unexpected error.

        Args:
            text: The error, as text.
        """
        self._record(FAILED_EVENT)
        self.failures.append(text)

    def _record(self, event: str) -> None:
        """Remember one delivery and whether it ran on the application's thread."""
        here = QThread.currentThread() is self._app.thread()
        self.on_app_thread = self.on_app_thread and here
        self.events.append(event)


@pytest.fixture
def signals(qtbot: QtBot) -> RunSignals:
    """Hand a test a new set of run signals.

    Args:
        qtbot: pytest-qt's helper; asking for it makes sure the application exists.

    Returns:
        Signals with no parent.
    """
    return RunSignals()


@pytest.fixture
def recorder(signals: RunSignals, qapp: QApplication) -> RunRecorder:
    """Hand a test a recorder connected to the run signals before any run starts.

    Args:
        signals: The signals to record.
        qapp: The test application.

    Returns:
        A recorder that has seen nothing yet.
    """
    return RunRecorder(signals, qapp)


@pytest.fixture
def runner(
    http_session: requests.Session, signals: RunSignals, recorder: RunRecorder
) -> Iterator[ScrapeRunner]:
    """Hand a test a runner with a real service, and make sure its thread ends afterwards.

    Args:
        http_session: Session the real service downloads with.
        signals: Where the runner announces its runs.
        recorder: Connected first, so it sees every signal before the test's own waits.

    Yields:
        A runner that is not running.
    """
    service = ScrapeService(
        JobPlanner(http_session, FakeDriverFactory(None), FakeDriverFactory(None))
    )
    scrape_runner = ScrapeRunner(service, SignalObserver(signals), signals)
    yield scrape_runner
    scrape_runner.stop()
    assert scrape_runner.wait(THREAD_EXIT_TIMEOUT_MS), "the runner thread did not end"


@pytest.fixture
def failing_runner(
    http_session: requests.Session, signals: RunSignals, recorder: RunRecorder
) -> Iterator[ScrapeRunner]:
    """Hand a test a runner whose first run fails with a programming error.

    Args:
        http_session: Session the service downloads with from its second run on.
        signals: Where the runner announces its runs.
        recorder: Connected first, so it sees every signal before the test's own waits.

    Yields:
        A runner that is not running.
    """
    service = FailsOnceService(
        JobPlanner(http_session, FakeDriverFactory(None), FakeDriverFactory(None))
    )
    scrape_runner = ScrapeRunner(service, SignalObserver(signals), signals)
    yield scrape_runner
    scrape_runner.stop()
    assert scrape_runner.wait(THREAD_EXIT_TIMEOUT_MS), "the runner thread did not end"


class TestScrapeRunner:
    """Checks the worker thread: reports, ending signals, refusal, stop and reuse."""

    def test_one_page_job_completes_after_its_reports(
        self,
        runner: ScrapeRunner,
        signals: RunSignals,
        recorder: RunRecorder,
        sample_site: SampleSite,
        qtbot: QtBot,
    ) -> None:
        """A one-page job reports log, progress, robots and page, then ``COMPLETED``."""
        with qtbot.waitSignal(signals.run_completed, timeout=RUN_TIMEOUT_MS) as blocker:
            runner.start_job(self._one_page_job(sample_site))
            assert runner.isRunning()
        result = blocker.args[0]
        assert isinstance(result, ScrapeResult)
        assert result.status is RunStatus.COMPLETED
        assert result.pages_scraped == 1
        assert recorder.results == [result]
        assert recorder.events[-1] == COMPLETED_EVENT
        before = set(recorder.events[:-1])
        assert {LOG_EVENT, PROGRESS_EVENT, ROBOTS_EVENT, PAGE_EVENT} <= before
        assert FAILED_EVENT not in recorder.events

    def test_receivers_run_on_the_app_thread(
        self,
        runner: ScrapeRunner,
        signals: RunSignals,
        recorder: RunRecorder,
        sample_site: SampleSite,
        qtbot: QtBot,
    ) -> None:
        """Every queued receiver of a run is called on the application's thread."""
        with qtbot.waitSignal(signals.run_completed, timeout=RUN_TIMEOUT_MS):
            runner.start_job(self._one_page_job(sample_site))
        assert len(recorder.events) > 1
        assert recorder.on_app_thread

    def test_start_job_while_running_raises(
        self,
        runner: ScrapeRunner,
        signals: RunSignals,
        recorder: RunRecorder,
        sample_site: SampleSite,
        qtbot: QtBot,
    ) -> None:
        """A second job during the politeness delay is refused; the first run goes on."""
        job = self._listing_job(sample_site, MIN_DELAY_SECONDS)
        with qtbot.waitSignal(signals.page_scraped, timeout=RUN_TIMEOUT_MS):
            runner.start_job(job)
        with qtbot.waitSignal(signals.run_completed, timeout=RUN_TIMEOUT_MS) as blocker:
            with pytest.raises(RunInProgressError):
                runner.start_job(job)
        assert blocker.args[0].status is RunStatus.PAGE_LIMIT
        assert blocker.args[0].pages_scraped == 2
        assert len(recorder.results) == 1

    def test_stop_during_the_delay_cancels_promptly(
        self, runner: ScrapeRunner, signals: RunSignals, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """``stop()`` cuts a 30 s delay short; the run ends ``CANCELLED`` with page 1 kept."""
        with qtbot.waitSignal(signals.page_scraped, timeout=RUN_TIMEOUT_MS):
            runner.start_job(self._listing_job(sample_site, LONG_DELAY_SECONDS))
        started = time.monotonic()
        with qtbot.waitSignal(signals.run_completed, timeout=PROMPT_STOP_TIMEOUT_MS) as blocker:
            runner.stop()
        assert time.monotonic() - started < PROMPT_STOP_SECONDS
        assert blocker.args[0].status is RunStatus.CANCELLED
        assert blocker.args[0].pages_scraped == 1

    def test_stop_without_a_run_changes_nothing(
        self, runner: ScrapeRunner, signals: RunSignals, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """``stop()`` twice before any run is harmless and does not cancel the next run."""
        runner.stop()
        runner.stop()
        assert not runner.isRunning()
        with qtbot.waitSignal(signals.run_completed, timeout=RUN_TIMEOUT_MS) as blocker:
            runner.start_job(self._one_page_job(sample_site))
        assert blocker.args[0].status is RunStatus.COMPLETED

    def test_second_job_runs_after_the_first_ended(
        self,
        runner: ScrapeRunner,
        signals: RunSignals,
        recorder: RunRecorder,
        sample_site: SampleSite,
        qtbot: QtBot,
    ) -> None:
        """A new job may start as soon as the previous run has announced its end."""
        job = self._one_page_job(sample_site)
        with qtbot.waitSignal(signals.run_completed, timeout=RUN_TIMEOUT_MS):
            runner.start_job(job)
        with qtbot.waitSignal(signals.run_completed, timeout=RUN_TIMEOUT_MS):
            runner.start_job(job)
        statuses = [result.status for result in recorder.results]
        assert statuses == [RunStatus.COMPLETED, RunStatus.COMPLETED]

    def test_programming_error_is_reported_as_run_failed(
        self,
        failing_runner: ScrapeRunner,
        signals: RunSignals,
        recorder: RunRecorder,
        sample_site: SampleSite,
        qtbot: QtBot,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """An escaping bug gives ``run_failed`` with its text, a logged traceback, no result."""
        job = self._one_page_job(sample_site)
        with qtbot.waitSignal(signals.run_failed, timeout=RUN_TIMEOUT_MS) as blocker:
            failing_runner.start_job(job)
        assert failing_runner.wait(THREAD_EXIT_TIMEOUT_MS)
        qtbot.wait(SETTLE_MS)
        assert "KeyError" in blocker.args[0]
        assert BUG_TEXT in blocker.args[0]
        assert recorder.results == []
        assert recorder.events.count(FAILED_EVENT) == 1
        logged = [record for record in caplog.records if record.name == RUNNER_LOGGER]
        assert len(logged) == 1
        assert logged[0].levelno == logging.ERROR
        assert logged[0].exc_info is not None

    def test_runner_is_usable_after_a_failed_run(
        self,
        failing_runner: ScrapeRunner,
        signals: RunSignals,
        recorder: RunRecorder,
        sample_site: SampleSite,
        qtbot: QtBot,
    ) -> None:
        """After ``run_failed`` the same runner completes the next job."""
        job = self._one_page_job(sample_site)
        with qtbot.waitSignal(signals.run_failed, timeout=RUN_TIMEOUT_MS):
            failing_runner.start_job(job)
        with qtbot.waitSignal(signals.run_completed, timeout=RUN_TIMEOUT_MS) as blocker:
            failing_runner.start_job(job)
        assert blocker.args[0].status is RunStatus.COMPLETED
        assert len(recorder.failures) == 1
        assert len(recorder.results) == 1

    def test_run_called_on_the_app_thread_is_refused(self, runner: ScrapeRunner) -> None:
        """Calling the thread body directly raises instead of blocking the window."""
        with pytest.raises(RuntimeError, match="start_job"):
            runner.run()

    def _one_page_job(self, sample_site: SampleSite) -> ScrapeJob:
        """An auto-detect job for the headings of the home page, which has no next page."""
        return ScrapeJob(
            start_url=sample_site.url(HOME_PATH),
            fetch_mode=FetchMode.HTTP,
            extract_mode=ExtractMode.AUTO,
            auto_kinds=frozenset({DatasetKind.HEADINGS}),
            item_selector="",
            fields=(),
            next_page="",
            max_pages=1,
            delay_seconds=MIN_DELAY_SECONDS,
        )

    def _listing_job(self, sample_site: SampleSite, delay_seconds: float) -> ScrapeJob:
        """A two-page listing job that holds ``delay_seconds`` between its pages."""
        return ScrapeJob(
            start_url=sample_site.url(LISTING_PATH),
            fetch_mode=FetchMode.HTTP,
            extract_mode=ExtractMode.SELECTORS,
            auto_kinds=frozenset(),
            item_selector="article.card",
            fields=LISTING_FIELDS,
            next_page="a.next",
            max_pages=2,
            delay_seconds=delay_seconds,
        )
