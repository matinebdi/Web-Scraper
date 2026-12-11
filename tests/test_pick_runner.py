import logging
import time
from collections.abc import Iterator
from typing import Final

import pytest
import requests
from PySide6.QtCore import QObject, Qt, QThread
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from scrapelab.core.models import FieldSpec, LogEntry, PickedPart
from scrapelab.ui.run.pick_runner import PickRunner
from scrapelab.ui.run.run_signals import RunSignals
from scrapelab.ui.run.signal_observer import SignalObserver
from tests.support.fake_pick_service import PICK_BUG_TEXT, FakePickService

RUN_TIMEOUT_MS: Final[int] = 10_000
PROMPT_STOP_TIMEOUT_MS: Final[int] = 3_000
THREAD_EXIT_TIMEOUT_MS: Final[int] = 5_000
SETTLE_MS: Final[int] = 100
PROMPT_STOP_SECONDS: Final[float] = 3.0
RUNNER_LOGGER: Final[str] = "scrapelab.ui.run.pick_runner"
PAGE: Final[str] = "https://example.com/shop.html"
PART: Final[PickedPart] = PickedPart(
    page_url=PAGE,
    item_selector="article.card",
    fields=(FieldSpec("title", "h3", ""), FieldSpec("link", "a", "href")),
    match_count=12,
)
LOG_EVENT: Final[str] = "log"
COMPLETED_EVENT: Final[str] = "completed"
FAILED_EVENT: Final[str] = "failed"


class PickRecorder(QObject):
    """Records, on the thread it is delivered on, everything a pick's signals carry.

    Every signal is connected with a queued connection, as the window connects them.

    Attributes:
        events: The name of every delivery in arrival order.
        parts: Every value delivered by ``pick_completed``.
        failures: Every text delivered by ``run_failed``.
        on_app_thread: Whether every delivery ran on the application's thread.
    """

    def __init__(self, signals: RunSignals, app: QApplication) -> None:
        """Create a recorder listening to the signals a pick emits.

        Args:
            signals: The signals to listen to.
            app: The application whose thread deliveries are compared with.
        """
        super().__init__()
        self._app: Final[QApplication] = app
        self.events: list[str] = []
        self.parts: list[PickedPart | None] = []
        self.failures: list[str] = []
        self.on_app_thread: bool = True
        queued = Qt.ConnectionType.QueuedConnection
        signals.log_added.connect(self.on_log, queued)
        signals.pick_completed.connect(self.on_completed, queued)
        signals.run_failed.connect(self.on_failed, queued)

    def on_log(self, entry: LogEntry) -> None:
        """Record a log line.

        Args:
            entry: The line.
        """
        self._record(LOG_EVENT)

    def on_completed(self, part: PickedPart | None) -> None:
        """Record the end of a pick.

        Args:
            part: What was picked, or ``None``.
        """
        self._record(COMPLETED_EVENT)
        self.parts.append(part)

    def on_failed(self, text: str) -> None:
        """Record a pick that ended with an unexpected error.

        Args:
            text: The error, as text.
        """
        self._record(FAILED_EVENT)
        self.failures.append(text)

    def saw_log(self) -> bool:
        """Tell whether a log line has arrived, for ``waitUntil``.

        Returns:
            True once at least one line has been delivered.
        """
        return LOG_EVENT in self.events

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
def recorder(signals: RunSignals, qapp: QApplication) -> PickRecorder:
    """Hand a test a recorder connected to the signals before any pick starts.

    Args:
        signals: The signals to record.
        qapp: The test application.

    Returns:
        A recorder that has seen nothing yet.
    """
    return PickRecorder(signals, qapp)


@pytest.fixture
def service(http_session: requests.Session) -> FakePickService:
    """Hand a test a stand-in pick service that starts no browser.

    Args:
        http_session: Passed on to the real class; never used.

    Returns:
        A service that gives ``PART`` and has not been asked anything yet.
    """
    fake = FakePickService(http_session)
    fake.part = PART
    return fake


@pytest.fixture
def runner(
    service: FakePickService, signals: RunSignals, recorder: PickRecorder
) -> Iterator[PickRunner]:
    """Hand a test a pick runner, and make sure its thread ends afterwards.

    Args:
        service: The stand-in service the runner runs.
        signals: Where the runner announces its picks.
        recorder: Connected first, so it sees every signal before the test's own waits.

    Yields:
        A runner that is not running.
    """
    pick_runner = PickRunner(service, SignalObserver(signals), signals)
    yield pick_runner
    pick_runner.stop()
    assert pick_runner.wait(THREAD_EXIT_TIMEOUT_MS), "the runner thread did not end"


class TestPickRunner:
    """Checks the worker thread: ending signals, refusal, stop and reuse."""

    def test_pick_completes_with_the_part(
        self,
        runner: PickRunner,
        signals: RunSignals,
        recorder: PickRecorder,
        service: FakePickService,
        qtbot: QtBot,
    ) -> None:
        """A pick logs, then ends with the part the service gave, on the app thread."""
        with qtbot.waitSignal(signals.pick_completed, timeout=RUN_TIMEOUT_MS) as blocker:
            runner.start_pick(f"  {PAGE}  ")
            assert runner.isRunning()
        assert blocker.args == [PART]
        assert service.calls == [PAGE]
        assert recorder.parts == [PART]
        assert recorder.events[0] == LOG_EVENT
        assert recorder.events[-1] == COMPLETED_EVENT
        assert FAILED_EVENT not in recorder.events
        assert recorder.on_app_thread

    def test_nothing_picked_completes_with_none(
        self,
        runner: PickRunner,
        signals: RunSignals,
        service: FakePickService,
        qtbot: QtBot,
    ) -> None:
        """When the service picked nothing, ``pick_completed`` carries ``None``."""
        service.part = None
        with qtbot.waitSignal(signals.pick_completed, timeout=RUN_TIMEOUT_MS) as blocker:
            runner.start_pick(PAGE)
        assert blocker.args == [None]

    def test_blank_address_is_refused_before_starting(
        self, runner: PickRunner, service: FakePickService
    ) -> None:
        """A blank address starts no thread."""
        with pytest.raises(ValueError, match="address"):
            runner.start_pick("   ")
        assert not runner.isRunning()
        assert service.calls == []

    def test_start_while_picking_raises(
        self,
        runner: PickRunner,
        signals: RunSignals,
        recorder: PickRecorder,
        service: FakePickService,
        qtbot: QtBot,
    ) -> None:
        """A second pick while the first waits is refused; the first goes on."""
        service.hold = True
        runner.start_pick(PAGE)
        qtbot.waitUntil(recorder.saw_log, timeout=RUN_TIMEOUT_MS)
        with pytest.raises(RuntimeError, match="still going"):
            runner.start_pick(PAGE)
        with qtbot.waitSignal(signals.pick_completed, timeout=PROMPT_STOP_TIMEOUT_MS):
            runner.stop()
        assert service.calls == [PAGE]

    def test_stop_ends_a_waiting_pick_promptly_with_none(
        self,
        runner: PickRunner,
        signals: RunSignals,
        recorder: PickRecorder,
        service: FakePickService,
        qtbot: QtBot,
    ) -> None:
        """``stop()`` ends a pick waiting for the click at once, with nothing picked."""
        service.hold = True
        runner.start_pick(PAGE)
        qtbot.waitUntil(recorder.saw_log, timeout=RUN_TIMEOUT_MS)
        started = time.monotonic()
        with qtbot.waitSignal(signals.pick_completed, timeout=PROMPT_STOP_TIMEOUT_MS) as blocker:
            runner.stop()
        assert time.monotonic() - started < PROMPT_STOP_SECONDS
        assert blocker.args == [None]

    def test_stop_without_a_pick_changes_nothing(
        self, runner: PickRunner, signals: RunSignals, qtbot: QtBot
    ) -> None:
        """``stop()`` twice before any pick is harmless and does not stop the next one."""
        runner.stop()
        runner.stop()
        assert not runner.isRunning()
        with qtbot.waitSignal(signals.pick_completed, timeout=RUN_TIMEOUT_MS) as blocker:
            runner.start_pick(PAGE)
        assert blocker.args == [PART]

    def test_second_pick_runs_after_the_first_ended(
        self,
        runner: PickRunner,
        signals: RunSignals,
        recorder: PickRecorder,
        service: FakePickService,
        qtbot: QtBot,
    ) -> None:
        """A new pick may start as soon as the previous one has announced its end."""
        with qtbot.waitSignal(signals.pick_completed, timeout=RUN_TIMEOUT_MS):
            runner.start_pick(PAGE)
        with qtbot.waitSignal(signals.pick_completed, timeout=RUN_TIMEOUT_MS):
            runner.start_pick(PAGE)
        assert recorder.parts == [PART, PART]
        assert service.calls == [PAGE, PAGE]

    def test_programming_error_is_reported_as_run_failed(
        self,
        runner: PickRunner,
        signals: RunSignals,
        recorder: PickRecorder,
        service: FakePickService,
        qtbot: QtBot,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """An escaping bug gives ``run_failed`` with its text, a logged traceback, no part."""
        service.failures_left = 1
        with qtbot.waitSignal(signals.run_failed, timeout=RUN_TIMEOUT_MS) as blocker:
            runner.start_pick(PAGE)
        assert runner.wait(THREAD_EXIT_TIMEOUT_MS)
        qtbot.wait(SETTLE_MS)
        assert "KeyError" in blocker.args[0]
        assert PICK_BUG_TEXT in blocker.args[0]
        assert recorder.parts == []
        assert recorder.events.count(FAILED_EVENT) == 1
        logged = [record for record in caplog.records if record.name == RUNNER_LOGGER]
        assert len(logged) == 1
        assert logged[0].levelno == logging.ERROR
        assert logged[0].exc_info is not None

    def test_runner_is_usable_after_a_failed_pick(
        self,
        runner: PickRunner,
        signals: RunSignals,
        recorder: PickRecorder,
        service: FakePickService,
        qtbot: QtBot,
    ) -> None:
        """After ``run_failed`` the same runner completes the next pick."""
        service.failures_left = 1
        with qtbot.waitSignal(signals.run_failed, timeout=RUN_TIMEOUT_MS):
            runner.start_pick(PAGE)
        with qtbot.waitSignal(signals.pick_completed, timeout=RUN_TIMEOUT_MS) as blocker:
            runner.start_pick(PAGE)
        assert blocker.args == [PART]
        assert len(recorder.failures) == 1

    def test_run_called_on_the_app_thread_is_refused(self, runner: PickRunner) -> None:
        """Calling the thread body directly raises instead of blocking the window."""
        with pytest.raises(RuntimeError, match="start_pick"):
            runner.run()
