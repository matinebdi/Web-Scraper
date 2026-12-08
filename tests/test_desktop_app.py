from collections.abc import Iterator
from pathlib import Path
from typing import Final

import pytest
import requests
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton
from pytestqt.qtbot import QtBot

from scrapelab.core.crawl.job_planner import JobPlanner
from scrapelab.core.crawl.scrape_service import ScrapeService
from scrapelab.core.exporters.csv_exporter import CsvExporter
from scrapelab.core.exporters.export_service import ExportService
from scrapelab.core.models import Dataset, DatasetKind, ExportFormat, RunStatus
from scrapelab.core.storage.history_store import HistoryStore
from scrapelab.core.storage.job_codec import JobCodec
from scrapelab.core.storage.recipe_store import RecipeStore
from scrapelab.ui.app.desktop_app import DesktopApp
from scrapelab.ui.app.main_window import MainWindow
from scrapelab.ui.app.theme import Theme
from scrapelab.ui.app.theme_manager import COLOURS
from scrapelab.ui.app.workspace_controller import WorkspaceController
from scrapelab.ui.panels.log_panel import LogPanel
from scrapelab.ui.panels.preview_panel import PreviewPanel
from scrapelab.ui.panels.results_panel import ResultsPanel
from scrapelab.ui.panels.run_status_bar import RunStatusBar
from scrapelab.ui.panels.setup_panel import NO_ADDRESS_MESSAGE, SetupPanel
from scrapelab.ui.panels.url_bar import UrlBar
from scrapelab.ui.run.download_runner import DownloadRunner
from scrapelab.ui.run.run_signals import RunSignals
from scrapelab.ui.run.scrape_runner import ScrapeRunner
from tests.support.fake_download_service import FakeDownloadService
from tests.support.fake_driver_factory import FakeDriverFactory
from tests.support.sample_site import SampleSite

RUN_TIMEOUT_MS: Final[int] = 15_000
THREAD_EXIT_TIMEOUT_MS: Final[int] = 5_000
GALLERY: Final[str] = "https://example.com/gallery.html"
IMAGES: Final[Dataset] = Dataset(
    "Images",
    DatasetKind.IMAGES,
    ("page_url", "src", "alt"),
    ((GALLERY, "https://example.com/a.png", "A"), (GALLERY, "https://example.com/b.png", "B")),
)


class BuiltApp:
    """The window and controller ``DesktopApp`` builds, with the stores it was given.

    Attributes:
        window: The main window, not shown.
        controller: The controller connecting it.
        history: The history store the application records runs in.
        downloads: The stand-in download service the application was given.
    """

    def __init__(
        self,
        window: MainWindow,
        controller: WorkspaceController,
        history: HistoryStore,
        downloads: FakeDownloadService,
    ) -> None:
        """Keep what a test inspects.

        Args:
            window: The main window, not shown.
            controller: The controller connecting it.
            history: The history store the application records runs in.
            downloads: The stand-in download service the application was given.
        """
        self.window = window
        self.controller = controller
        self.history = history
        self.downloads = downloads

    def runner(self) -> ScrapeRunner:
        """Find the runner the window owns.

        Returns:
            The runner.
        """
        found = self.window.findChild(ScrapeRunner)
        assert isinstance(found, ScrapeRunner), "the window owns a runner"
        return found

    def download_runner(self) -> DownloadRunner:
        """Find the download runner the window owns.

        Returns:
            The download runner.
        """
        found = self.window.findChild(DownloadRunner)
        assert isinstance(found, DownloadRunner), "the window owns a download runner"
        return found

    def run_button(self) -> QPushButton:
        """Find the setup panel's Run button.

        Returns:
            The button.
        """
        found = self.window.findChild(QPushButton, "runButton")
        assert isinstance(found, QPushButton), "the setup panel has a Run button"
        return found

    def is_idle(self) -> bool:
        """Tell whether no run is going and Run is enabled.

        Returns:
            True once the run has ended and been shown.
        """
        threads_ended = not self.runner().isRunning() and not self.download_runner().isRunning()
        return self.run_button().isEnabled() and threads_ended


@pytest.fixture
def built(qapp: QApplication, qtbot: QtBot, tmp_path: Path) -> Iterator[BuiltApp]:
    """Build the application's window on the test application, then tear it down.

    The application's look is restored afterwards, and the window is closed and deleted.

    Args:
        qapp: The test session's application, which ``DesktopApp`` reuses.
        qtbot: pytest-qt's helper; asking for it makes sure the application exists.
        tmp_path: The test's own folder for exports, recipes and history.

    Yields:
        The built window and controller, not shown.
    """
    style_name = qapp.style().name()
    palette = QPalette(qapp.palette())
    font = QFont(qapp.font())
    history = HistoryStore(tmp_path / "history.json")
    with requests.Session() as session:
        downloads = FakeDownloadService(session, tmp_path / "downloads")
        app = DesktopApp(
            ScrapeService(JobPlanner(session, FakeDriverFactory(None))),
            ExportService(tmp_path / "exports", {ExportFormat.CSV: CsvExporter()}),
            RecipeStore(tmp_path / "recipes", JobCodec()),
            history,
            downloads,
        )
        window, controller = app._build(DesktopApp._application())
        built_app = BuiltApp(window, controller, history, downloads)
        yield built_app
        controller.shutdown()
        assert built_app.runner().wait(THREAD_EXIT_TIMEOUT_MS)
        assert built_app.download_runner().wait(THREAD_EXIT_TIMEOUT_MS)
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.setStyleSheet("")
    qapp.setPalette(palette)
    qapp.setFont(font)
    qapp.setStyle(style_name)


class TestDesktopApp:
    """Checks the build step without entering the event loop."""

    def test_existing_application_is_reused(self, qapp: QApplication) -> None:
        """With a ``QApplication`` running, no second one is made."""
        assert DesktopApp._application() is qapp

    def test_build_gives_a_complete_hidden_window(self, built: BuiltApp) -> None:
        """The window holds every panel and owns the signals, both runners and the controller."""
        window = built.window
        assert not window.isVisible()
        assert built.controller.parent() is window
        for kind in (UrlBar, SetupPanel, ResultsPanel, PreviewPanel, LogPanel):
            assert window.findChild(kind) is not None, kind.__name__
        assert isinstance(window.statusBar(), RunStatusBar)
        assert isinstance(window.findChild(RunSignals), RunSignals)
        assert not built.runner().isRunning()
        assert not built.download_runner().isRunning()

    def test_theme_is_applied_and_its_button_is_connected(
        self, built: BuiltApp, qapp: QApplication
    ) -> None:
        """The light theme is applied; the header button switches to the dark one."""
        light = QColor(COLOURS[Theme.LIGHT]["window"])
        dark = QColor(COLOURS[Theme.DARK]["window"])
        assert qapp.palette().color(QPalette.ColorRole.Window) == light
        button = built.window.findChild(QPushButton, "themeButton")
        assert isinstance(button, QPushButton)
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        assert qapp.palette().color(QPalette.ColorRole.Window) == dark

    def test_run_button_reaches_the_controller(self, built: BuiltApp) -> None:
        """Run with no address is refused by the controller, in the status bar."""
        QTest.mouseClick(built.run_button(), Qt.MouseButton.LeftButton)
        status = built.window.statusBar()
        assert NO_ADDRESS_MESSAGE in status.currentMessage()

    def test_analyse_runs_through_runner_signals_and_history(
        self, built: BuiltApp, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """Analyse from the address bar runs on the thread and comes back to the panels."""
        url_bar = built.window.findChild(UrlBar)
        assert isinstance(url_bar, UrlBar)
        url_bar.set_url(sample_site.url("/index.html"))
        analyse = built.window.findChild(QPushButton, "analyseButton")
        assert isinstance(analyse, QPushButton)
        QTest.mouseClick(analyse, Qt.MouseButton.LeftButton)
        assert not built.is_idle()
        qtbot.waitUntil(built.is_idle, timeout=RUN_TIMEOUT_MS)
        results = built.window.findChild(ResultsPanel)
        assert isinstance(results, ResultsPanel)
        assert results.datasets()
        word = built.window.findChild(QLabel, "statusWord")
        assert isinstance(word, QLabel)
        assert word.text() == "Finished"
        assert [record.status for record in built.history.records()] == [RunStatus.COMPLETED]

    def test_save_files_runs_through_the_download_runner(
        self, built: BuiltApp, qtbot: QtBot
    ) -> None:
        """"Save files" reaches the controller, runs on the thread and shows the file column."""
        results = built.window.findChild(ResultsPanel)
        assert isinstance(results, ResultsPanel)
        results.show_datasets((IMAGES,))
        button = built.window.findChild(QPushButton, "saveFilesButton")
        assert isinstance(button, QPushButton)
        assert button.isEnabled()
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        assert not built.is_idle()
        qtbot.waitUntil(built.is_idle, timeout=RUN_TIMEOUT_MS)
        assert built.downloads.calls == [("Images", "src")]
        assert results.datasets()[0].columns[-1] == "file"
        word = built.window.findChild(QLabel, "statusWord")
        assert isinstance(word, QLabel)
        assert word.text() == "Files saved"
        assert built.history.records() == ()
