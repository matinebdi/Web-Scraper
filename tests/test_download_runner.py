import logging
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Final

import pytest
import requests
from PySide6.QtCore import QObject, Qt, QThread
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from scrapelab.core.limits import MAX_DOWNLOAD_BYTES, MAX_DOWNLOAD_FILES
from scrapelab.core.models import FILE_COLUMN, Dataset, DatasetKind, DownloadResult, LogEntry
from scrapelab.ui.run.download_runner import DownloadRunner
from scrapelab.ui.run.run_signals import RunSignals
from scrapelab.ui.run.signal_observer import SignalObserver
from tests.support.fake_download_service import DOWNLOAD_BUG_TEXT, FakeDownloadService

RUN_TIMEOUT_MS: Final[int] = 10_000
PROMPT_STOP_TIMEOUT_MS: Final[int] = 3_000
THREAD_EXIT_TIMEOUT_MS: Final[int] = 5_000
SETTLE_MS: Final[int] = 100
PROMPT_STOP_SECONDS: Final[float] = 3.0
RUNNER_LOGGER: Final[str] = "scrapelab.ui.run.download_runner"
PAGE: Final[str] = "https://example.com/gallery.html"
PICTURES: Final[tuple[str, ...]] = (
    "https://example.com/a.png",
    "https://example.com/b.png",
    "https://example.com/c.png",
)
IMAGES: Final[Dataset] = Dataset(
    "Images",
    DatasetKind.IMAGES,
    ("page_url", "src", "alt"),
    tuple((PAGE, picture, f"Picture {number}") for number, picture in enumerate(PICTURES)),
)
LOG_EVENT: Final[str] = "log"
PROGRESS_EVENT: Final[str] = "progress"
COMPLETED_EVENT: Final[str] = "completed"
FAILED_EVENT: Final[str] = "failed"
SMALL_FILES: Final[int] = 2
SMALL_BYTES: Final[int] = 1_000


class DownloadRecorder(QObject):
    """Records, on the thread it is delivered on, everything a download's signals carry.

    Every signal is connected with a queued connection, as the window connects them.

    Attributes:
        events: The name of every delivery in arrival order.
        progress: Every progress report, as file number and file count.
        results: Every result delivered by ``download_completed``.
        failures: Every text delivered by ``run_failed``.
        on_app_thread: Whether every delivery ran on the application's thread.
    """

    def __init__(self, signals: RunSignals, app: QApplication) -> None:
        """Create a recorder listening to the signals a download emits.

        Args:
            signals: The signals to listen to.
            app: The application whose thread deliveries are compared with.
        """
        super().__init__()
        self._app: Final[QApplication] = app
        self.events: list[str] = []
        self.progress: list[tuple[int, int]] = []
        self.results: list[DownloadResult] = []
        self.failures: list[str] = []
        self.on_app_thread: bool = True
        queued = Qt.ConnectionType.QueuedConnection
        signals.log_added.connect(self.on_log, queued)
        signals.progress_changed.connect(self.on_progress, queued)
        signals.download_completed.connect(self.on_completed, queued)
        signals.run_failed.connect(self.on_failed, queued)

    def on_log(self, entry: LogEntry) -> None:
        """Record a log line.

        Args:
            entry: The line.
        """
        self._record(LOG_EVENT)

    def on_progress(self, file_number: int, file_count: int) -> None:
        """Record a progress report.

        Args:
            file_number: The file now being saved.
            file_count: The number of files to save.
        """
        self._record(PROGRESS_EVENT)
        self.progress.append((file_number, file_count))

    def on_completed(self, result: DownloadResult) -> None:
        """Record the end of a download.

        Args:
            result: How the download ended.
        """
        self._record(COMPLETED_EVENT)
        self.results.append(result)

    def on_failed(self, text: str) -> None:
        """Record a download that ended with an unexpected error.

        Args:
            text: The error, as text.
        """
        self._record(FAILED_EVENT)
        self.failures.append(text)

    def saw_progress(self) -> bool:
        """Tell whether a progress report has arrived, for ``waitUntil``.

        Waiting on ``progress_changed`` itself would end at its first delivery while the
        worker's next reports are still queued for the blocker, which then no longer
        exists; waiting on what the recorder saw avoids that.

        Returns:
            True once at least one report has been delivered.
        """
        return bool(self.progress)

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
def recorder(signals: RunSignals, qapp: QApplication) -> DownloadRecorder:
    """Hand a test a recorder connected to the signals before any download starts.

    Args:
        signals: The signals to record.
        qapp: The test application.

    Returns:
        A recorder that has seen nothing yet.
    """
    return DownloadRecorder(signals, qapp)


@pytest.fixture
def service(http_session: requests.Session, tmp_path: Path) -> FakeDownloadService:
    """Hand a test a stand-in download service that saves nothing.

    Args:
        http_session: Passed on to the real class; never used.
        tmp_path: The test's own folder, the root of the made-up paths.

    Returns:
        A service that has not been asked anything yet.
    """
    return FakeDownloadService(http_session, tmp_path / "downloads")


@pytest.fixture
def runner(
    service: FakeDownloadService, signals: RunSignals, recorder: DownloadRecorder
) -> Iterator[DownloadRunner]:
    """Hand a test a download runner, and make sure its thread ends afterwards.

    Args:
        service: The stand-in service the runner runs.
        signals: Where the runner announces its downloads.
        recorder: Connected first, so it sees every signal before the test's own waits.

    Yields:
        A runner that is not running.
    """
    download_runner = DownloadRunner(service, SignalObserver(signals), signals)
    yield download_runner
    download_runner.stop()
    assert download_runner.wait(THREAD_EXIT_TIMEOUT_MS), "the runner thread did not end"


class TestDownloadRunner:
    """Checks the worker thread: reports, ending signals, refusal, stop and reuse."""

    def test_download_completes_after_its_reports(
        self,
        runner: DownloadRunner,
        signals: RunSignals,
        recorder: DownloadRecorder,
        service: FakeDownloadService,
        qtbot: QtBot,
    ) -> None:
        """A download reports each file, then ends with the dataset and its file column."""
        with qtbot.waitSignal(signals.download_completed, timeout=RUN_TIMEOUT_MS) as blocker:
            runner.start_download(IMAGES, "src")
            assert runner.isRunning()
        result = blocker.args[0]
        assert isinstance(result, DownloadResult)
        assert result.saved == len(PICTURES)
        assert not result.cancelled
        assert result.dataset.columns == IMAGES.columns + (FILE_COLUMN,)
        assert service.calls == [("Images", "src")]
        assert recorder.results == [result]
        assert recorder.progress == [(1, 3), (2, 3), (3, 3)]
        assert recorder.events[-1] == COMPLETED_EVENT
        assert recorder.events.count(LOG_EVENT) == len(PICTURES)
        assert FAILED_EVENT not in recorder.events

    def test_receivers_run_on_the_app_thread(
        self,
        runner: DownloadRunner,
        signals: RunSignals,
        recorder: DownloadRecorder,
        qtbot: QtBot,
    ) -> None:
        """Every queued receiver of a download is called on the application's thread."""
        with qtbot.waitSignal(signals.download_completed, timeout=RUN_TIMEOUT_MS):
            runner.start_download(IMAGES, "src")
        assert len(recorder.events) > 1
        assert recorder.on_app_thread

    def test_start_while_downloading_raises(
        self,
        runner: DownloadRunner,
        signals: RunSignals,
        recorder: DownloadRecorder,
        service: FakeDownloadService,
        qtbot: QtBot,
    ) -> None:
        """A second download while the first waits is refused; the first goes on."""
        service.hold = True
        runner.start_download(IMAGES, "src")
        qtbot.waitUntil(recorder.saw_progress, timeout=RUN_TIMEOUT_MS)
        with pytest.raises(RuntimeError, match="still going"):
            runner.start_download(IMAGES, "alt")
        with qtbot.waitSignal(signals.download_completed, timeout=PROMPT_STOP_TIMEOUT_MS):
            runner.stop()
        assert service.calls == [("Images", "src")]
        assert len(recorder.results) == 1

    def test_stop_cancels_promptly(
        self,
        runner: DownloadRunner,
        signals: RunSignals,
        recorder: DownloadRecorder,
        service: FakeDownloadService,
        qtbot: QtBot,
    ) -> None:
        """``stop()`` ends a waiting download at once; its result says it was stopped."""
        service.hold = True
        runner.start_download(IMAGES, "src")
        qtbot.waitUntil(recorder.saw_progress, timeout=RUN_TIMEOUT_MS)
        started = time.monotonic()
        ended = signals.download_completed
        with qtbot.waitSignal(ended, timeout=PROMPT_STOP_TIMEOUT_MS) as blocker:
            runner.stop()
        assert time.monotonic() - started < PROMPT_STOP_SECONDS
        assert blocker.args[0].cancelled

    def test_stop_without_a_download_changes_nothing(
        self, runner: DownloadRunner, signals: RunSignals, qtbot: QtBot
    ) -> None:
        """``stop()`` twice before any download is harmless and does not stop the next one."""
        runner.stop()
        runner.stop()
        assert not runner.isRunning()
        with qtbot.waitSignal(signals.download_completed, timeout=RUN_TIMEOUT_MS) as blocker:
            runner.start_download(IMAGES, "src")
        assert not blocker.args[0].cancelled

    def test_second_download_runs_after_the_first_ended(
        self,
        runner: DownloadRunner,
        signals: RunSignals,
        recorder: DownloadRecorder,
        service: FakeDownloadService,
        qtbot: QtBot,
    ) -> None:
        """A new download may start as soon as the previous one has announced its end."""
        with qtbot.waitSignal(signals.download_completed, timeout=RUN_TIMEOUT_MS):
            runner.start_download(IMAGES, "src")
        with qtbot.waitSignal(signals.download_completed, timeout=RUN_TIMEOUT_MS):
            runner.start_download(IMAGES, "src")
        assert len(recorder.results) == 2
        assert service.calls == [("Images", "src"), ("Images", "src")]

    def test_a_download_runs_on_the_service_it_is_given(
        self,
        runner: DownloadRunner,
        signals: RunSignals,
        service: FakeDownloadService,
        qtbot: QtBot,
    ) -> None:
        """A service given to one download runs it; the next one is back on the runner's own."""
        small = service.limited(SMALL_FILES, SMALL_BYTES)
        with qtbot.waitSignal(signals.download_completed, timeout=RUN_TIMEOUT_MS):
            runner.start_download(IMAGES, "src", small)
        with qtbot.waitSignal(signals.download_completed, timeout=RUN_TIMEOUT_MS):
            runner.start_download(IMAGES, "src")
        expected = [(SMALL_FILES, SMALL_BYTES), (MAX_DOWNLOAD_FILES, MAX_DOWNLOAD_BYTES)]
        assert service.limits_used == expected

    def test_unknown_column_is_refused_before_starting(
        self, runner: DownloadRunner, service: FakeDownloadService
    ) -> None:
        """A column the dataset does not have starts no thread."""
        with pytest.raises(ValueError, match="no column"):
            runner.start_download(IMAGES, "href")
        assert not runner.isRunning()
        assert service.calls == []

    def test_programming_error_is_reported_as_run_failed(
        self,
        runner: DownloadRunner,
        signals: RunSignals,
        recorder: DownloadRecorder,
        service: FakeDownloadService,
        qtbot: QtBot,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """An escaping bug gives ``run_failed`` with its text, a logged traceback, no result."""
        service.failures_left = 1
        with qtbot.waitSignal(signals.run_failed, timeout=RUN_TIMEOUT_MS) as blocker:
            runner.start_download(IMAGES, "src")
        assert runner.wait(THREAD_EXIT_TIMEOUT_MS)
        qtbot.wait(SETTLE_MS)
        assert "KeyError" in blocker.args[0]
        assert DOWNLOAD_BUG_TEXT in blocker.args[0]
        assert recorder.results == []
        assert recorder.events.count(FAILED_EVENT) == 1
        logged = [record for record in caplog.records if record.name == RUNNER_LOGGER]
        assert len(logged) == 1
        assert logged[0].levelno == logging.ERROR
        assert logged[0].exc_info is not None

    def test_runner_is_usable_after_a_failed_download(
        self,
        runner: DownloadRunner,
        signals: RunSignals,
        recorder: DownloadRecorder,
        service: FakeDownloadService,
        qtbot: QtBot,
    ) -> None:
        """After ``run_failed`` the same runner completes the next download."""
        service.failures_left = 1
        with qtbot.waitSignal(signals.run_failed, timeout=RUN_TIMEOUT_MS):
            runner.start_download(IMAGES, "src")
        with qtbot.waitSignal(signals.download_completed, timeout=RUN_TIMEOUT_MS) as blocker:
            runner.start_download(IMAGES, "src")
        assert blocker.args[0].saved == len(PICTURES)
        assert len(recorder.failures) == 1
        assert len(recorder.results) == 1

    def test_run_called_on_the_app_thread_is_refused(self, runner: DownloadRunner) -> None:
        """Calling the thread body directly raises instead of blocking the window."""
        with pytest.raises(RuntimeError, match="start_download"):
            runner.run()
