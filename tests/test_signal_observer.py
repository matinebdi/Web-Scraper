import threading
from datetime import datetime, timezone
from typing import Final

import pytest
from PySide6.QtCore import QObject, Qt, QThread
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.models import (
    Dataset,
    DatasetKind,
    FetchedPage,
    FrameStage,
    LogEntry,
    LogLevel,
    PreviewFrame,
    RobotsVerdict,
)
from scrapelab.ui.run.run_signals import RunSignals
from scrapelab.ui.run.signal_observer import SignalObserver

PAGE_URL: Final[str] = "https://example.com/list.html"
AT: Final[datetime] = datetime(2026, 12, 7, 14, 2, 11, tzinfo=timezone.utc)
SIGNAL_TIMEOUT_MS: Final[int] = 1_000
JOIN_TIMEOUT_SECONDS: Final[float] = 5.0
ENTRY: Final[LogEntry] = LogEntry(AT, LogLevel.WARNING, "Slow page.")
VERDICT: Final[RobotsVerdict] = RobotsVerdict(
    PAGE_URL, False, "https://example.com/robots.txt", "Disallow: /"
)
FRAME: Final[PreviewFrame] = PreviewFrame(PAGE_URL, 2, FrameStage.MATCHED, b"\x89PNG", 3)
PAGE: Final[FetchedPage] = FetchedPage(PAGE_URL, 200, "<html></html>", 2)
DATASETS: Final[tuple[Dataset, ...]] = (
    Dataset("Links", DatasetKind.LINKS, ("page_url", "href"), ((PAGE_URL, "/next"),)),
)


class ThreadProbe(QObject):
    """Records, for every progress report it receives, whether it ran on the app's thread.

    Attributes:
        received: Every ``(page_number, max_pages)`` pair received.
        on_app_thread: Whether every delivery ran on the application's thread.
    """

    def __init__(self, app: QApplication) -> None:
        """Create a probe that has received nothing.

        Args:
            app: The application whose thread deliveries are compared with.
        """
        super().__init__()
        self._app: Final[QApplication] = app
        self.received: list[tuple[int, int]] = []
        self.on_app_thread: bool = True

    def on_progress(self, page_number: int, max_pages: int) -> None:
        """Record one progress report and the thread it arrived on.

        Args:
            page_number: Page now being worked on.
            max_pages: Most pages the run may scrape.
        """
        here = QThread.currentThread() is self._app.thread()
        self.on_app_thread = self.on_app_thread and here
        self.received.append((page_number, max_pages))


@pytest.fixture
def signals(qtbot: QtBot) -> RunSignals:
    """Hand a test a new set of run signals.

    Args:
        qtbot: pytest-qt's helper; asking for it makes sure the application exists.

    Returns:
        Signals with no parent.
    """
    return RunSignals()


class TestSignalObserver:
    """Checks that each observer report becomes the matching signal with the same values."""

    def test_is_a_crawl_observer_and_not_a_qt_object(self, signals: RunSignals) -> None:
        """The adapter plugs into the core seam without being a Qt object itself."""
        observer = SignalObserver(signals)
        assert isinstance(observer, CrawlObserver)
        assert not isinstance(observer, QObject)

    def test_log_emits_log_added(self, signals: RunSignals, qtbot: QtBot) -> None:
        """``log`` emits ``log_added`` with the entry."""
        observer = SignalObserver(signals)
        with qtbot.waitSignal(signals.log_added, timeout=SIGNAL_TIMEOUT_MS) as blocker:
            observer.log(ENTRY)
        assert blocker.args == [ENTRY]

    def test_progress_emits_progress_changed(self, signals: RunSignals, qtbot: QtBot) -> None:
        """``progress`` emits ``progress_changed`` with page number and limit."""
        observer = SignalObserver(signals)
        with qtbot.waitSignal(signals.progress_changed, timeout=SIGNAL_TIMEOUT_MS) as blocker:
            observer.progress(2, 10)
        assert blocker.args == [2, 10]

    def test_robots_checked_emits_robots_checked(self, signals: RunSignals, qtbot: QtBot) -> None:
        """``robots_checked`` emits ``robots_checked`` with the verdict."""
        observer = SignalObserver(signals)
        with qtbot.waitSignal(signals.robots_checked, timeout=SIGNAL_TIMEOUT_MS) as blocker:
            observer.robots_checked(VERDICT)
        assert blocker.args == [VERDICT]

    def test_frame_captured_emits_frame_captured(self, signals: RunSignals, qtbot: QtBot) -> None:
        """``frame_captured`` emits ``frame_captured`` with the picture."""
        observer = SignalObserver(signals)
        with qtbot.waitSignal(signals.frame_captured, timeout=SIGNAL_TIMEOUT_MS) as blocker:
            observer.frame_captured(FRAME)
        assert blocker.args == [FRAME]

    def test_page_done_emits_page_scraped(self, signals: RunSignals, qtbot: QtBot) -> None:
        """``page_done`` emits ``page_scraped`` with the page and its datasets."""
        observer = SignalObserver(signals)
        with qtbot.waitSignal(signals.page_scraped, timeout=SIGNAL_TIMEOUT_MS) as blocker:
            observer.page_done(PAGE, DATASETS)
        assert blocker.args == [PAGE, DATASETS]

    def test_report_from_a_worker_thread_arrives_on_the_app_thread(
        self, signals: RunSignals, qtbot: QtBot, qapp: QApplication
    ) -> None:
        """A report made on another thread reaches a queued receiver on the app's thread."""
        observer = SignalObserver(signals)
        probe = ThreadProbe(qapp)
        signals.progress_changed.connect(probe.on_progress, Qt.ConnectionType.QueuedConnection)
        worker = threading.Thread(target=observer.progress, args=(3, 7))
        with qtbot.waitSignal(signals.progress_changed, timeout=SIGNAL_TIMEOUT_MS):
            worker.start()
        worker.join(JOIN_TIMEOUT_SECONDS)
        assert not worker.is_alive()
        assert probe.received == [(3, 7)]
        assert probe.on_app_thread
