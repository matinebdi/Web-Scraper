from datetime import datetime, timezone
from pathlib import Path
from typing import Final

import pytest
from PySide6.QtCore import QObject
from pytestqt.qtbot import QtBot

from scrapelab.core.models import (
    Dataset,
    DatasetKind,
    DownloadResult,
    ExtractMode,
    FetchedPage,
    FetchMode,
    FrameStage,
    LogEntry,
    LogLevel,
    PreviewFrame,
    RobotsVerdict,
    RunStatus,
    ScrapeJob,
    ScrapeResult,
)
from scrapelab.ui.run.run_signals import RunSignals

PAGE_URL: Final[str] = "https://example.com/list.html"
AT: Final[datetime] = datetime(2026, 12, 7, 14, 2, 11, tzinfo=timezone.utc)
SIGNAL_TIMEOUT_MS: Final[int] = 1_000
ENTRY: Final[LogEntry] = LogEntry(AT, LogLevel.INFO, "Page 1 scraped.")
VERDICT: Final[RobotsVerdict] = RobotsVerdict(
    PAGE_URL, True, "https://example.com/robots.txt", ""
)
FRAME: Final[PreviewFrame] = PreviewFrame(PAGE_URL, 1, FrameStage.LOADING, b"\x89PNG", 0)
PAGE: Final[FetchedPage] = FetchedPage(PAGE_URL, 200, "<html></html>", 1)
DATASETS: Final[tuple[Dataset, ...]] = (
    Dataset("Headings", DatasetKind.HEADINGS, ("page_url", "text"), ((PAGE_URL, "Title"),)),
)
JOB: Final[ScrapeJob] = ScrapeJob(
    start_url=PAGE_URL,
    fetch_mode=FetchMode.HTTP,
    extract_mode=ExtractMode.AUTO,
    auto_kinds=frozenset({DatasetKind.HEADINGS}),
    item_selector="",
    fields=(),
    next_page="",
    max_pages=1,
    delay_seconds=1.0,
)
RESULT: Final[ScrapeResult] = ScrapeResult(JOB, RunStatus.COMPLETED, DATASETS, 1, "Done.", AT, AT)
DOWNLOAD: Final[DownloadResult] = DownloadResult(
    DATASETS[0], Path("downloads") / "1", 0, 1, 0, False, "No file was saved."
)


@pytest.fixture
def signals(qtbot: QtBot) -> RunSignals:
    """Hand a test a new set of run signals.

    Args:
        qtbot: pytest-qt's helper; asking for it makes sure the application exists.

    Returns:
        Signals with no parent.
    """
    return RunSignals()


class TestRunSignals:
    """Checks that every signal of a run carries the values documented for it."""

    def test_parent_is_kept(self, qtbot: QtBot) -> None:
        """Signals made with a parent belong to that parent."""
        parent = QObject()
        signals = RunSignals(parent)
        assert signals.parent() is parent

    def test_log_added_carries_the_entry(self, signals: RunSignals, qtbot: QtBot) -> None:
        """``log_added`` delivers the log entry it was emitted with."""
        with qtbot.waitSignal(signals.log_added, timeout=SIGNAL_TIMEOUT_MS) as blocker:
            signals.log_added.emit(ENTRY)
        assert blocker.args == [ENTRY]

    def test_progress_changed_carries_page_and_limit(
        self, signals: RunSignals, qtbot: QtBot
    ) -> None:
        """``progress_changed`` delivers the page number and the page limit."""
        with qtbot.waitSignal(signals.progress_changed, timeout=SIGNAL_TIMEOUT_MS) as blocker:
            signals.progress_changed.emit(2, 50)
        assert blocker.args == [2, 50]

    def test_robots_checked_carries_the_verdict(self, signals: RunSignals, qtbot: QtBot) -> None:
        """``robots_checked`` delivers the robots.txt verdict."""
        with qtbot.waitSignal(signals.robots_checked, timeout=SIGNAL_TIMEOUT_MS) as blocker:
            signals.robots_checked.emit(VERDICT)
        assert blocker.args == [VERDICT]

    def test_frame_captured_carries_the_frame(self, signals: RunSignals, qtbot: QtBot) -> None:
        """``frame_captured`` delivers the preview picture."""
        with qtbot.waitSignal(signals.frame_captured, timeout=SIGNAL_TIMEOUT_MS) as blocker:
            signals.frame_captured.emit(FRAME)
        assert blocker.args == [FRAME]

    def test_page_scraped_carries_page_and_datasets(
        self, signals: RunSignals, qtbot: QtBot
    ) -> None:
        """``page_scraped`` delivers the page and the tuple of its datasets unchanged."""
        with qtbot.waitSignal(signals.page_scraped, timeout=SIGNAL_TIMEOUT_MS) as blocker:
            signals.page_scraped.emit(PAGE, DATASETS)
        assert blocker.args == [PAGE, DATASETS]
        assert isinstance(blocker.args[1], tuple)

    def test_run_completed_carries_the_result(self, signals: RunSignals, qtbot: QtBot) -> None:
        """``run_completed`` delivers the result object itself."""
        with qtbot.waitSignal(signals.run_completed, timeout=SIGNAL_TIMEOUT_MS) as blocker:
            signals.run_completed.emit(RESULT)
        assert blocker.args[0] is RESULT

    def test_run_failed_carries_the_text(self, signals: RunSignals, qtbot: QtBot) -> None:
        """``run_failed`` delivers the error text."""
        with qtbot.waitSignal(signals.run_failed, timeout=SIGNAL_TIMEOUT_MS) as blocker:
            signals.run_failed.emit("KeyError: 'a bug'")
        assert blocker.args == ["KeyError: 'a bug'"]

    def test_download_completed_carries_the_result(
        self, signals: RunSignals, qtbot: QtBot
    ) -> None:
        """``download_completed`` delivers the download result object itself."""
        with qtbot.waitSignal(signals.download_completed, timeout=SIGNAL_TIMEOUT_MS) as blocker:
            signals.download_completed.emit(DOWNLOAD)
        assert blocker.args[0] is DOWNLOAD
