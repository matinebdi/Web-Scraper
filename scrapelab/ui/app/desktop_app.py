from pathlib import Path
from typing import Final

from PySide6.QtWidgets import QApplication

from scrapelab.core.crawl.scrape_service import ScrapeService
from scrapelab.core.downloads.download_service import DownloadService
from scrapelab.core.exporters.export_service import ExportService
from scrapelab.core.limits import MAX_AUTO_PICTURE_BYTES, MAX_AUTO_PICTURES
from scrapelab.core.pick.pick_service import PickService
from scrapelab.core.storage.history_store import HistoryStore
from scrapelab.core.storage.recipe_store import RecipeStore
from scrapelab.ui.app.main_window import MainWindow
from scrapelab.ui.app.theme_manager import ThemeManager
from scrapelab.ui.app.workspace_controller import WorkspaceController
from scrapelab.ui.dialogs.user_dialogs import UserDialogs
from scrapelab.ui.panels.log_panel import LogPanel
from scrapelab.ui.panels.preview_panel import PreviewPanel
from scrapelab.ui.panels.results_panel import ResultsPanel
from scrapelab.ui.panels.run_status_bar import RunStatusBar
from scrapelab.ui.panels.selector_fields_editor import SelectorFieldsEditor
from scrapelab.ui.panels.setup_panel import SetupPanel
from scrapelab.ui.panels.thumbnail_cache import ThumbnailCache
from scrapelab.ui.panels.url_bar import UrlBar
from scrapelab.ui.run.download_runner import DownloadRunner
from scrapelab.ui.run.pick_runner import PickRunner
from scrapelab.ui.run.run_signals import RunSignals
from scrapelab.ui.run.scrape_runner import ScrapeRunner
from scrapelab.ui.run.signal_observer import SignalObserver

APPLICATION_NAME: Final[str] = "Web Scraper"
QT_ARGUMENTS: Final[tuple[str, ...]] = ("scrapelab",)


class DesktopApp:
    """Builds the Qt application, the window with its panels, the runners and the controller.

    ``run`` then shows the window and runs the event loop until the window is closed.
    Building is kept apart from the event loop, so a test can build the whole window on
    the application it already has and inspect it without blocking. The window owns
    every object it needs for its lifetime: the panels, the run signals, the scrape
    runner, the download runner, the pick runner and the controller are its Qt children,
    and the controller keeps the theme manager and the dialogs. The three runners report
    through one ``SignalObserver`` on the same ``RunSignals``. The pictures fetched by themselves
    after a run are saved by ``downloads.limited(MAX_AUTO_PICTURES,
    MAX_AUTO_PICTURE_BYTES)``, made here, on the same download runner; "Save files"
    uses ``downloads`` itself. The results panel's tables show the pictures saved inside
    the download service's folder through one ``ThumbnailCache``.
    """

    def __init__(
        self,
        service: ScrapeService,
        exports: ExportService,
        recipes: RecipeStore,
        history: HistoryStore,
        downloads: DownloadService,
        picks: PickService,
        work_folder: Path,
    ) -> None:
        """Create the desktop front end; nothing is built until ``run``.

        Args:
            service: Runs each job, on the runner's worker thread.
            exports: Writes the results to files inside the export folder.
            recipes: Saves and loads recipes.
            history: Records every ended run.
            downloads: Saves the files behind a column of addresses, on the download
                runner's worker thread; its limits must be at least
                ``MAX_AUTO_PICTURES`` files and ``MAX_AUTO_PICTURE_BYTES``, since the
                picture service is made from it with those.
            picks: Lets the user pick a part of a page in Chrome's window, on the pick
                runner's worker thread.
            work_folder: The folder the stores, the exports and the downloads live in;
                named in the activity log and opened by the header's Work folder button.
        """
        self._service: Final[ScrapeService] = service
        self._exports: Final[ExportService] = exports
        self._recipes: Final[RecipeStore] = recipes
        self._history: Final[HistoryStore] = history
        self._downloads: Final[DownloadService] = downloads
        self._picks: Final[PickService] = picks
        self._work_folder: Final[Path] = work_folder

    def run(self) -> int:
        """Show the window and run the event loop until the window is closed.

        When the loop ends, any run, download or pick still going is stopped and its thread
        waited for.

        Returns:
            The process exit code the event loop ends with, 0 after a normal close.

        Raises:
            RuntimeError: If a Qt application of another kind than ``QApplication``
                already exists, or Qt has no Fusion style.
            ValueError: If the downloads folder cannot be resolved for the thumbnails,
                or the download service's limits are below the automatic picture limits.
        """
        app = self._application()
        window, controller = self._build(app)
        window.show()
        code = app.exec()
        # Closing the window already stopped the run; this also covers a loop that ended
        # another way, so no runner's thread outlives the window that owns it.
        controller.shutdown()
        return code

    @staticmethod
    def _application() -> QApplication:
        """The running ``QApplication``, created on first use and reused afterwards.

        Raises:
            RuntimeError: If a Qt application of another kind already exists.
        """
        existing = QApplication.instance()
        if existing is None:
            app = QApplication(list(QT_ARGUMENTS))
            app.setApplicationName(APPLICATION_NAME)
            app.setApplicationDisplayName(APPLICATION_NAME)
            return app
        if not isinstance(existing, QApplication):
            raise RuntimeError("a Qt application without widgets is already running")
        return existing

    def _build(self, app: QApplication) -> tuple[MainWindow, WorkspaceController]:
        """Build the theme, the panels, the window, the runners and the controller.

        Nothing is shown and the event loop is not entered.

        Args:
            app: The application the theme is applied to.

        Returns:
            The window, not shown yet, and the controller connecting it, a child of
            the window.

        Raises:
            RuntimeError: If Qt has no Fusion style.
            ValueError: If the downloads folder cannot be resolved for the thumbnails,
                or the download service's limits are below the automatic picture limits.
        """
        pictures = self._downloads.limited(MAX_AUTO_PICTURES, MAX_AUTO_PICTURE_BYTES)
        theme = ThemeManager(app)
        url_bar = UrlBar()
        setup = SetupPanel(SelectorFieldsEditor())
        preview = PreviewPanel()
        results = ResultsPanel(preview, ThumbnailCache(self._downloads.root))
        log = LogPanel()
        status = RunStatusBar()
        window = MainWindow(url_bar, setup, results, log, status)
        signals = RunSignals(window)
        observer = SignalObserver(signals)
        runner = ScrapeRunner(self._service, observer, signals, window)
        download_runner = DownloadRunner(self._downloads, observer, signals, window)
        pick_runner = PickRunner(self._picks, observer, signals, window)
        dialogs = UserDialogs(window, self._recipes, self._history)
        controller = WorkspaceController(
            window,
            url_bar,
            setup,
            results,
            preview,
            log,
            status,
            runner,
            download_runner,
            pick_runner,
            signals,
            dialogs,
            self._exports,
            self._downloads,
            pictures,
            self._recipes,
            self._history,
            theme,
            self._work_folder,
            window,
        )
        return window, controller
