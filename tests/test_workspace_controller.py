import csv
import time
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Final

import pytest
import requests
from PySide6.QtCore import QCoreApplication, QDeadlineTimer, QEvent, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPalette, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QTabBar,
    QTableView,
    QWidget,
)
from pytestqt.qtbot import QtBot

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.crawl.job_planner import JobPlanner
from scrapelab.core.crawl.scrape_service import ScrapeService
from scrapelab.core.crawl.sign_in_gate import SignInGate
from scrapelab.core.exporters.csv_exporter import CsvExporter
from scrapelab.core.exporters.export_service import ExportService
from scrapelab.core.exporters.json_exporter import JsonExporter
from scrapelab.core.exporters.sqlite_exporter import SqliteExporter
from scrapelab.core.exporters.xlsx_exporter import XlsxExporter
from scrapelab.core.limits import (
    MAX_AUTO_PICTURE_BYTES,
    MAX_AUTO_PICTURES,
    MAX_DOWNLOAD_BYTES,
    MAX_DOWNLOAD_FILES,
    MIN_DELAY_SECONDS,
)
from scrapelab.core.models import (
    Dataset,
    DatasetKind,
    ExportFormat,
    ExtractMode,
    FetchMode,
    FieldSpec,
    FrameStage,
    PickedPart,
    PreviewFrame,
    Recipe,
    RobotsVerdict,
    RunStatus,
    ScrapeJob,
    ScrapeResult,
)
from scrapelab.core.storage.history_store import HistoryStore
from scrapelab.core.storage.job_codec import JobCodec
from scrapelab.core.storage.recipe_store import RecipeStore
from scrapelab.ui.app.main_window import NO_RECIPE_TEXT, MainWindow
from scrapelab.ui.app.theme import Theme
from scrapelab.ui.app.theme_manager import ThemeManager
from scrapelab.ui.app.workspace_controller import (
    CHROME_CLOSED_REMEDY,
    CHROME_GONE_WORDS,
    CHROME_REMEDY,
    DOWNLOAD_IN_PROGRESS_MESSAGE,
    DOWNLOAD_SEPARATOR_TEXT,
    DOWNLOAD_STOP_MESSAGE,
    EXPORT_FAILED_TITLE,
    NO_ADDRESS_COLUMN_MESSAGE,
    NO_TABLE_MESSAGE,
    RUN_BEFORE_DOWNLOAD_MESSAGE,
    NOTHING_TO_EXPORT_TITLE,
    PICK_BUSY_MESSAGE,
    PICK_IN_PROGRESS_MESSAGE,
    PICK_STOP_MESSAGE,
    UNEXPECTED_PICK_TITLE,
    WORK_FOLDER_MESSAGE,
    PICTURES_LIMITED_MESSAGE,
    PICTURES_MESSAGE,
    RUN_IN_PROGRESS_MESSAGE,
    SAVE_FAILED_TITLE,
    SEPARATOR_TEXT,
    STOP_MESSAGE,
    UNEXPECTED_DOWNLOAD_TITLE,
    UNEXPECTED_ERROR_TITLE,
    WorkspaceController,
)
from scrapelab.ui.dialogs.user_dialogs import UserDialogs
from scrapelab.ui.panels.dataset_table_model import DECORATION_ROLE, DatasetTableModel
from scrapelab.ui.panels.log_panel import LogPanel
from scrapelab.ui.panels.preview_panel import PreviewPanel
from scrapelab.ui.panels.results_panel import PREVIEW_TAB_TEXT, REFUSED_TAB_TEXT, ResultsPanel
from scrapelab.ui.panels.run_status_bar import (
    PICKING_TEXT,
    READY_TEXT,
    STARTING_TEXT,
    STATUS_WORDS,
    RunStatusBar,
)
from scrapelab.ui.panels.selector_fields_editor import SelectorFieldsEditor
from scrapelab.ui.panels.setup_panel import (
    FETCH_CHOICES,
    NO_ADDRESS_MESSAGE,
    NO_ITEM_MESSAGE,
    SetupPanel,
)
from scrapelab.ui.panels.thumbnail_cache import ThumbnailCache
from scrapelab.ui.panels.url_bar import ALLOWED_TEXT, BLOCKED_TEXT, UrlBar
from scrapelab.ui.run.download_runner import DownloadRunner
from scrapelab.ui.run.pick_runner import PickRunner
from scrapelab.ui.run.run_signals import RunSignals
from scrapelab.ui.run.scrape_runner import ScrapeRunner
from scrapelab.ui.run.signal_observer import SignalObserver
from tests.support.fake_download_service import DOWNLOAD_BUG_TEXT, FakeDownloadService
from tests.support.fake_driver_factory import FakeDriverFactory
from tests.support.fake_pick_service import FakePickService
from tests.support.sample_site import SampleSite

RUN_TIMEOUT_MS: Final[int] = 15_000
PROMPT_STOP_TIMEOUT_MS: Final[int] = 4_000
PROMPT_STOP_SECONDS: Final[float] = 4.0
THREAD_EXIT_TIMEOUT_MS: Final[int] = 5_000
LONG_DELAY_SECONDS: Final[float] = 30.0
HOME_PATH: Final[str] = "/index.html"
LISTING_PATH: Final[str] = "/listing/page-1.html"
STAFF_PATH: Final[str] = "/private/staff.html"
LISTING_PAGES: Final[int] = 3
CARDS_PER_PAGE: Final[int] = 4
BUG_TEXT: Final[str] = "a bug in the service"
FOREVER: Final[QDeadlineTimer.ForeverConstant] = QDeadlineTimer.ForeverConstant.Forever
EXPORT_BUTTON_NAMES: Final[tuple[str, ...]] = (
    "exportCsvButton",
    "exportJsonButton",
    "exportExcelButton",
    "exportSqliteButton",
)
PICTURE_WIDTH: Final[int] = 64
PICTURE_HEIGHT: Final[int] = 40
PICTURE_FILE_NAME: Final[str] = "frame.png"
LISTING_FIELDS: Final[tuple[FieldSpec, ...]] = (
    FieldSpec("title", "h2.title", ""),
    FieldSpec("price", "span.price", ""),
)
SHOWN_DATASETS: Final[tuple[Dataset, ...]] = (
    Dataset(
        "Records",
        DatasetKind.RECORDS,
        ("page_url", "title"),
        (("https://example.com/", "Oak Side Table"), ("https://example.com/", "Linen Cushion")),
    ),
    Dataset("Links", DatasetKind.LINKS, ("page_url", "text"), (("https://example.com/", "Next"),)),
)


GALLERY: Final[str] = "https://example.com/gallery.html"
PICTURES: Final[tuple[str, ...]] = (
    "https://example.com/a.png",
    "https://example.com/b.png",
    "https://example.com/c.png",
)
IMAGES: Final[Dataset] = Dataset(
    "Images",
    DatasetKind.IMAGES,
    ("page_url", "src", "alt"),
    tuple((GALLERY, picture, f"Picture {number}") for number, picture in enumerate(PICTURES)),
)
HEADINGS: Final[Dataset] = Dataset(
    "Headings", DatasetKind.HEADINGS, ("page_url", "text"), ((GALLERY, "Gallery"),)
)
NO_IMAGES: Final[Dataset] = Dataset("Images", DatasetKind.IMAGES, ("page_url", "src", "alt"), ())
PRODUCTS: Final[Dataset] = Dataset(
    "Records",
    DatasetKind.RECORDS,
    ("page_url", "title", "link", "picture"),
    (
        (GALLERY, "Oak Side Table", "https://example.com/oak.html", PICTURES[0]),
        (GALLERY, "Linen Cushion", "https://example.com/linen.html", PICTURES[1]),
    ),
)
SAVE_BUTTON: Final[str] = "saveFilesButton"
DOWNLOAD_EXPORT_NAME: Final[str] = "saved.csv"
LAST_FILE_TEXT: Final[str] = f"File {len(PICTURES)} of {len(PICTURES)}"
MANY_PICTURES: Final[int] = MAX_AUTO_PICTURES + 5
MANY_IMAGES: Final[Dataset] = Dataset(
    "Images",
    DatasetKind.IMAGES,
    ("page_url", "src", "alt"),
    tuple(
        (GALLERY, f"https://example.com/p{number}.png", f"Picture {number}")
        for number in range(MANY_PICTURES)
    ),
)
SESSION_GONE_MESSAGE: Final[str] = (
    "BrowserError: Chrome could not run the preview script: invalid session id"
)
NO_CHROME_MESSAGE: Final[str] = "BrowserError: Chrome could not be started"
SHOP: Final[str] = "https://example.com/shop.html"
PICKED_FIELDS: Final[tuple[FieldSpec, ...]] = (
    FieldSpec("title", "h3 a", "title"),
    FieldSpec("link", "h3 a", "href"),
    FieldSpec("price", "p.price", ""),
    FieldSpec("picture", "img", "src"),
)
PICKED: Final[PickedPart] = PickedPart(SHOP, "article.card", PICKED_FIELDS, 20)
OLD_SELECTORS: Final[ScrapeJob] = ScrapeJob(
    start_url=SHOP,
    fetch_mode=FetchMode.HTTP,
    extract_mode=ExtractMode.SELECTORS,
    auto_kinds=frozenset(),
    item_selector="li.item",
    fields=LISTING_FIELDS,
    next_page="",
    max_pages=2,
    delay_seconds=MIN_DELAY_SECONDS,
)
PICKED_ONE: Final[PickedPart] = replace(PICKED, match_count=1)
PICKED_LINE: Final[str] = (
    "The selectors are filled in: 20 parts of the page match. Press Run to scrape them."
)
PICKED_ONE_LINE: Final[str] = (
    "The selectors are filled in: 1 part of the page matches. Press Run to scrape it."
)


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


class PreparedService(ScrapeService):
    """A service that ends every job at once as the test prepared, contacting no one.

    Attributes:
        status: How each run ends.
        datasets: What each run found.
        pages: How many pages each run says it scraped.
        message: The sentence each run ends with.
    """

    def __init__(self, planner: JobPlanner) -> None:
        """Create a service whose runs end as completed, with nothing found.

        Args:
            planner: Passed on to the real class; never used.
        """
        super().__init__(planner)
        self.status: RunStatus = RunStatus.COMPLETED
        self.datasets: tuple[Dataset, ...] = ()
        self.pages: int = 1
        self.message: str = "Finished."

    def run(
        self,
        job: ScrapeJob,
        observer: CrawlObserver,
        cancel: CancelFlag,
        sign_in: SignInGate | None = None,
    ) -> ScrapeResult:
        """End the job as prepared.

        Args:
            job: What the test asks for.
            observer: Not told anything.
            cancel: Not looked at.
            sign_in: Not looked at.

        Returns:
            The prepared ending of this job.
        """
        now = datetime.now().astimezone()
        return ScrapeResult(job, self.status, self.datasets, self.pages, self.message, now, now)


class WaitWatchingRunner(ScrapeRunner):
    """A real runner that notes whether a widget was visible each time it was waited for.

    Attributes:
        visible_at_wait: Whether the watched widget was visible, once per ``wait`` call.
    """

    def __init__(
        self, service: ScrapeService, observer: SignalObserver, signals: RunSignals, watched: QWidget
    ) -> None:
        """Create a runner that watches one widget.

        Args:
            service: Runs each job.
            observer: Receives the reports of each run.
            signals: Where the end of each run is announced.
            watched: The widget whose visibility is noted at every wait.
        """
        super().__init__(service, observer, signals)
        self._watched: Final[QWidget] = watched
        self.visible_at_wait: list[bool] = []

    def wait(self, deadline: QDeadlineTimer | QDeadlineTimer.ForeverConstant | int = FOREVER) -> bool:
        """Note the widget's visibility, then wait as the real runner does.

        Args:
            deadline: How long to wait, as Qt takes it.

        Returns:
            Whether the thread had ended before the deadline.
        """
        self.visible_at_wait.append(self._watched.isVisible())
        return super().wait(deadline)


class DriverFactories:
    """The two browser factories of a workspace's planner, kept apart for the checks.

    Both fail like a machine without Chrome, and count how often they were asked.

    Attributes:
        hidden: Starts the hidden browser, for "Chrome, shown here".
        window: Starts the browser in its own window, for "Chrome, in its own window".
    """

    def __init__(self) -> None:
        """Create two factories that have not been asked yet."""
        self.hidden = FakeDriverFactory(None)
        self.window = FakeDriverFactory(None)

    def planner(self, session: requests.Session) -> JobPlanner:
        """Make a planner that starts browsers with these two factories.

        Args:
            session: The session the planner downloads with.

        Returns:
            The planner.
        """
        return JobPlanner(session, self.hidden, self.window)


class FakeUserDialogs(UserDialogs):
    """Answers the controller's questions at once with prepared answers, and records them.

    Attributes:
        export_path: The answer to "where to save"; ``None`` answers as a cancel.
        recipe_name: The answer to "which name"; ``None`` answers as a cancel.
        recipe_to_open: Name of the saved recipe "chosen" in the recipe dialog, loaded
            from the store; ``None`` answers as a cancel.
        download_column: The answer to "which column's files"; ``None`` answers as a
            cancel.
        export_folders: Every folder an export question started in.
        column_questions: Every set of columns the user was asked to choose from.
        name_suggestions: Every name suggested to the user.
        messages: Every message box shown, as title and text.
        history_shown: How many times the history dialog was shown.
        opened_folders: Every folder the file manager was asked to show.
    """

    def __init__(self, parent: QWidget, recipes: RecipeStore, history: HistoryStore) -> None:
        """Create a stand-in that has not been asked anything yet.

        Args:
            parent: The window, passed on to the real class.
            recipes: The store a chosen recipe is loaded from.
            history: The history store, passed on to the real class.
        """
        super().__init__(parent, recipes, history)
        self._store: Final[RecipeStore] = recipes
        self.export_path: Path | None = None
        self.recipe_name: str | None = None
        self.recipe_to_open: str | None = None
        self.download_column: str | None = None
        self.export_folders: list[Path] = []
        self.column_questions: list[tuple[str, ...]] = []
        self.name_suggestions: list[str] = []
        self.messages: list[tuple[str, str]] = []
        self.history_shown: int = 0
        self.opened_folders: list[Path] = []

    def ask_export_path(self, export_format: ExportFormat, folder: Path) -> Path | None:
        """Record the folder, create it as the real dialog does, and give the prepared path.

        Args:
            export_format: The format asked about.
            folder: The folder the question starts in.

        Returns:
            The prepared ``export_path``.
        """
        self.export_folders.append(folder)
        folder.mkdir(parents=True, exist_ok=True)
        return self.export_path

    def choose_download_column(self, columns: tuple[str, ...]) -> str | None:
        """Record the columns offered and give the prepared column.

        Args:
            columns: The columns the user is asked to choose from.

        Returns:
            The prepared ``download_column``.
        """
        self.column_questions.append(columns)
        return self.download_column

    def ask_recipe_name(self, suggestion: str) -> str | None:
        """Record the suggestion and give the prepared name.

        Args:
            suggestion: The name suggested to the user.

        Returns:
            The prepared ``recipe_name``.
        """
        self.name_suggestions.append(suggestion)
        return self.recipe_name

    def choose_recipe(self) -> Recipe | None:
        """Load the prepared recipe from the store, as the real dialog would.

        Returns:
            The recipe named ``recipe_to_open``, or ``None`` when no name is prepared.
        """
        if self.recipe_to_open is None:
            return None
        return self._store.load(self.recipe_to_open)

    def show_history(self) -> None:
        """Count the request instead of showing the dialog."""
        self.history_shown += 1

    def open_folder(self, folder: Path) -> None:
        """Record the folder instead of opening the file manager.

        Args:
            folder: The folder the user asked to see.
        """
        self.opened_folders.append(folder)

    def show_message(self, title: str, text: str) -> None:
        """Record the message instead of showing it.

        Args:
            title: The message box's title.
            text: The message.
        """
        self.messages.append((title, text))


class Workspace:
    """The window, its panels, a real runner and the controller, wired as the app does.

    Attributes:
        url_bar: The address bar.
        setup: The setup panel.
        preview: The live preview.
        results: The results panel.
        log: The activity log.
        status: The status bar.
        window: The main window.
        signals: The run's signals.
        runner: The real runner.
        downloads: The stand-in download service, which saves nothing.
        picture_downloads: The stand-in's limited copy for the pictures after a run,
            which answers through ``downloads``.
        download_runner: The real download runner.
        picks: The stand-in pick service, which starts no browser.
        pick_runner: The real pick runner.
        work_folder: The work folder the controller names and opens.
        dialogs: The stand-in asker.
        exports: The export service, rooted in the test's folder.
        recipes: The recipe store, in the test's folder.
        history: The history store, in the test's folder.
        theme: The theme manager.
        controller: The controller under test.
    """

    def __init__(
        self,
        service: ScrapeService,
        downloads: FakeDownloadService,
        folder: Path,
        app: QApplication,
    ) -> None:
        """Build everything around one service, with every file under one folder.

        Pages load over plain HTTP and "Show the pictures" is off, so a test that is
        not about them sees only what it asks for; ``choose_fetch_mode`` and
        ``show_pictures`` change that.

        Args:
            service: Runs the jobs.
            downloads: Pretends to save the files of a dataset.
            folder: Where exports, recipes and history are written.
            app: The application the theme is applied to.
        """
        self.url_bar = UrlBar()
        self.setup = SetupPanel(SelectorFieldsEditor())
        self.preview = PreviewPanel()
        self.results = ResultsPanel(self.preview, ThumbnailCache(downloads.root))
        self.log = LogPanel()
        self.status = RunStatusBar()
        self.window = MainWindow(self.url_bar, self.setup, self.results, self.log, self.status)
        self.signals = RunSignals(self.window)
        self.runner = self._new_runner(service)
        self.downloads = downloads
        self.picture_downloads = downloads.limited(MAX_AUTO_PICTURES, MAX_AUTO_PICTURE_BYTES)
        self.download_runner = DownloadRunner(downloads, SignalObserver(self.signals), self.signals)
        self._pick_session: Final[requests.Session] = requests.Session()
        self.picks = FakePickService(self._pick_session)
        self.pick_runner = PickRunner(self.picks, SignalObserver(self.signals), self.signals)
        self.work_folder = folder
        self.recipes = RecipeStore(folder / "recipes", JobCodec())
        self.history = HistoryStore(folder / "history.json")
        self.dialogs = FakeUserDialogs(self.window, self.recipes, self.history)
        self.exports = ExportService(
            folder / "exports",
            {
                ExportFormat.CSV: CsvExporter(),
                ExportFormat.JSON: JsonExporter(),
                ExportFormat.XLSX: XlsxExporter(),
                ExportFormat.SQLITE: SqliteExporter(),
            },
        )
        self.theme = ThemeManager(app)
        self.controller = WorkspaceController(
            self.window,
            self.url_bar,
            self.setup,
            self.results,
            self.preview,
            self.log,
            self.status,
            self.runner,
            self.download_runner,
            self.pick_runner,
            self.signals,
            self.dialogs,
            self.exports,
            self.downloads,
            self.picture_downloads,
            self.recipes,
            self.history,
            self.theme,
            self.work_folder,
            self.window,
        )
        self.choose_fetch_mode(FetchMode.HTTP)
        self.show_pictures(False)

    def choose_fetch_mode(self, mode: FetchMode) -> None:
        """Choose how pages load under "How to load pages", as the user would.

        Args:
            mode: The way to load pages.
        """
        combo = self.window.findChild(QComboBox, "fetchModeCombo")
        assert isinstance(combo, QComboBox), "the setup panel has the loading choice"
        modes = [choice[0] for choice in FETCH_CHOICES]
        combo.setCurrentIndex(modes.index(mode))

    def show_pictures(self, shown: bool) -> None:
        """Tick or untick "Show the pictures", as the user would.

        Args:
            shown: Whether the pictures a run finds are fetched.
        """
        box = self.window.findChild(QCheckBox, "picturesCheck")
        assert isinstance(box, QCheckBox), "the setup panel has the pictures tick"
        box.setChecked(shown)

    def _new_runner(self, service: ScrapeService) -> ScrapeRunner:
        """Make the runner; a subclass may return a watching one.

        Args:
            service: Runs the jobs.

        Returns:
            A real runner on the workspace's signals.
        """
        return ScrapeRunner(service, SignalObserver(self.signals), self.signals)

    def is_idle(self) -> bool:
        """Tell whether no run or download is going and Run is enabled again.

        Returns:
            True once the run or the download has ended and been shown.
        """
        runners = (self.runner, self.download_runner, self.pick_runner)
        threads_ended = not any(runner.isRunning() for runner in runners)
        return self._button("runButton").isEnabled() and threads_ended

    def history_written(self) -> bool:
        """Tell whether at least one run is in the history.

        Returns:
            True once the end of a run has been handled and recorded.
        """
        return bool(self.history.records())

    def has_results(self) -> bool:
        """Tell whether the results panel shows at least one dataset.

        Returns:
            True once a dataset tab is shown.
        """
        return bool(self.results.datasets())

    def is_live(self) -> bool:
        """Tell whether the preview shows its "Live" badge.

        Returns:
            True while the badge is shown.
        """
        badge = self.preview.findChild(QLabel, "previewLive")
        assert isinstance(badge, QLabel), "the preview has a Live badge"
        return badge.isVisibleTo(self.preview)

    def first_log_line(self) -> str:
        """Read the log's first line, which names the work folder.

        Returns:
            The first line the log shows.
        """
        return self.log_text().splitlines()[0]

    def log_text(self) -> str:
        """Read the activity log.

        Returns:
            Every line the log shows, joined by line breaks.
        """
        view = self.window.findChild(QPlainTextEdit, "logView")
        assert isinstance(view, QPlainTextEdit), "the log has a text view"
        return view.toPlainText()

    def status_word(self) -> str:
        """Read the status bar's word.

        Returns:
            The word, such as Ready or Finished.
        """
        return self._label("statusWord").text()

    def chip_text(self) -> str:
        """Read the robots.txt chip.

        Returns:
            The chip's text; empty while it is hidden.
        """
        chip = self._label("robotsChip")
        return "" if chip.isHidden() else chip.text()

    def tab_texts(self) -> list[str]:
        """Read the results tabs.

        Returns:
            The texts of the tabs, left to right.
        """
        tabs = self.window.findChild(QTabBar, "resultTabs")
        assert isinstance(tabs, QTabBar), "the results panel has a tab bar"
        return [tabs.tabText(index) for index in range(tabs.count())]

    def shown_page(self) -> QWidget | None:
        """Find the page the results panel shows below its tabs.

        Returns:
            The current page, or None when there is none.
        """
        pages = self.window.findChild(QStackedWidget, "resultPages")
        assert isinstance(pages, QStackedWidget), "the results panel has stacked pages"
        return pages.currentWidget()

    def is_enabled(self, name: str) -> bool:
        """Tell whether the push button with this object name is enabled.

        Args:
            name: The button's object name.

        Returns:
            Whether the button can be pressed.
        """
        return self._button(name).isEnabled()

    def label_text(self, name: str) -> str:
        """Read the label with this object name.

        Args:
            name: The label's object name, such as ``pageLabel``.

        Returns:
            The label's text.
        """
        return self._label(name).text()

    def note(self) -> str:
        """Read the whole note on the right of the status bar.

        Returns:
            The note's full text, as its tooltip holds it.
        """
        return self._label("statusNote").toolTip()

    def select_tab(self, index: int) -> None:
        """Select a results tab, as a click on it would.

        Args:
            index: The tab's position; 0 is Live preview.
        """
        tabs = self.window.findChild(QTabBar, "resultTabs")
        assert isinstance(tabs, QTabBar), "the results panel has a tab bar"
        tabs.setCurrentIndex(index)

    def is_saving(self) -> bool:
        """Tell whether the status bar reports a file being saved.

        Returns:
            True once "File n of m" is shown.
        """
        return self.label_text("pageLabel").startswith("File ")

    def header(self) -> str:
        """Read the recipe name the header shows.

        Returns:
            The header's recipe text.
        """
        return self._label("recipeName").text()

    def address_field(self) -> QLineEdit:
        """Find the address bar's text field.

        Returns:
            The field.
        """
        found = self.window.findChild(QLineEdit, "urlField")
        assert isinstance(found, QLineEdit), "the address bar has a field"
        return found

    def click(self, name: str) -> None:
        """Click the push button with this object name, as the user would.

        Args:
            name: The button's object name.
        """
        QTest.mouseClick(self._button(name), Qt.MouseButton.LeftButton)

    def close(self) -> None:
        """Stop the run, the download and the pick, close the window and delete every widget."""
        self.controller.shutdown()
        assert self.runner.wait(THREAD_EXIT_TIMEOUT_MS), "the runner thread did not end"
        assert self.download_runner.wait(THREAD_EXIT_TIMEOUT_MS), "the download did not end"
        assert self.pick_runner.wait(THREAD_EXIT_TIMEOUT_MS), "the pick did not end"
        self._pick_session.close()
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def _button(self, name: str) -> QPushButton:
        """The window's push button with this object name."""
        found = self.window.findChild(QPushButton, name)
        assert isinstance(found, QPushButton), f"no button named {name}"
        return found

    def _label(self, name: str) -> QLabel:
        """The window's label with this object name."""
        found = self.window.findChild(QLabel, name)
        assert isinstance(found, QLabel), f"no label named {name}"
        return found


class WatchedWorkspace(Workspace):
    """A workspace whose runner notes whether the window was visible at each wait.

    Attributes:
        watching_runner: The runner, typed as the watching kind.
    """

    def __init__(
        self,
        service: ScrapeService,
        downloads: FakeDownloadService,
        folder: Path,
        app: QApplication,
    ) -> None:
        """Build the workspace around a watching runner.

        Args:
            service: Runs the jobs.
            downloads: Pretends to save the files of a dataset.
            folder: Where exports, recipes and history are written.
            app: The application the theme is applied to.
        """
        super().__init__(service, downloads, folder, app)
        assert isinstance(self.runner, WaitWatchingRunner)
        self.watching_runner: WaitWatchingRunner = self.runner

    def _new_runner(self, service: ScrapeService) -> ScrapeRunner:
        """Make a runner that watches the window.

        Args:
            service: Runs the jobs.

        Returns:
            The watching runner.
        """
        return WaitWatchingRunner(service, SignalObserver(self.signals), self.signals, self.window)


@pytest.fixture
def app_look(qapp: QApplication) -> Iterator[QApplication]:
    """Restore the application's style, palette, font and style sheet after a test.

    Args:
        qapp: The test session's application.

    Yields:
        The application, whose look the test may change.
    """
    style_name = qapp.style().name()
    palette = QPalette(qapp.palette())
    font = QFont(qapp.font())
    yield qapp
    qapp.setStyleSheet("")
    qapp.setPalette(palette)
    qapp.setFont(font)
    qapp.setStyle(style_name)


@pytest.fixture
def factories() -> DriverFactories:
    """Hand a test the two browser factories its workspace's planner uses.

    Returns:
        Two factories that fail like a machine without Chrome.
    """
    return DriverFactories()


@pytest.fixture
def workspace(
    http_session: requests.Session,
    tmp_path: Path,
    app_look: QApplication,
    qtbot: QtBot,
    factories: DriverFactories,
) -> Iterator[Workspace]:
    """Hand a test a wired workspace with a real service, and tear it all down afterwards.

    Args:
        http_session: Session the real service downloads with.
        tmp_path: The test's own folder for exports, recipes and history.
        app_look: The application, whose look is restored afterwards.
        qtbot: pytest-qt's helper; asking for it makes sure the application exists.
        factories: The browser factories of the planner.

    Yields:
        The workspace, idle.
    """
    service = ScrapeService(factories.planner(http_session))
    downloads = FakeDownloadService(http_session, tmp_path / "downloads")
    built = Workspace(service, downloads, tmp_path, app_look)
    yield built
    built.close()


@pytest.fixture
def failing_workspace(
    http_session: requests.Session, tmp_path: Path, app_look: QApplication, qtbot: QtBot
) -> Iterator[Workspace]:
    """Hand a test a workspace whose first run fails with a programming error.

    Args:
        http_session: Session the service downloads with from its second run on.
        tmp_path: The test's own folder for exports, recipes and history.
        app_look: The application, whose look is restored afterwards.
        qtbot: pytest-qt's helper; asking for it makes sure the application exists.

    Yields:
        The workspace, idle.
    """
    service = FailsOnceService(DriverFactories().planner(http_session))
    downloads = FakeDownloadService(http_session, tmp_path / "downloads")
    built = Workspace(service, downloads, tmp_path, app_look)
    yield built
    built.close()


@pytest.fixture
def prepared_service(http_session: requests.Session) -> PreparedService:
    """Hand a test a service whose runs end as the test prepares them.

    Args:
        http_session: Session of the planner the real class is given; never used.

    Returns:
        A service whose runs end as completed, with nothing found.
    """
    return PreparedService(DriverFactories().planner(http_session))


@pytest.fixture
def prepared_workspace(
    prepared_service: PreparedService,
    http_session: requests.Session,
    tmp_path: Path,
    app_look: QApplication,
    qtbot: QtBot,
) -> Iterator[Workspace]:
    """Hand a test a workspace whose runs end as ``prepared_service`` says.

    Args:
        prepared_service: The service of the workspace, which the test prepares.
        http_session: Session the stand-in download service is given; never used.
        tmp_path: The test's own folder for exports, recipes and history.
        app_look: The application, whose look is restored afterwards.
        qtbot: pytest-qt's helper; asking for it makes sure the application exists.

    Yields:
        The workspace, idle.
    """
    downloads = FakeDownloadService(http_session, tmp_path / "downloads")
    built = Workspace(prepared_service, downloads, tmp_path, app_look)
    yield built
    built.close()


@pytest.fixture
def watched_workspace(
    http_session: requests.Session, tmp_path: Path, app_look: QApplication, qtbot: QtBot
) -> Iterator[WatchedWorkspace]:
    """Hand a test a workspace whose runner notes the window's visibility at each wait.

    Args:
        http_session: Session the real service downloads with.
        tmp_path: The test's own folder for exports, recipes and history.
        app_look: The application, whose look is restored afterwards.
        qtbot: pytest-qt's helper; asking for it makes sure the application exists.

    Yields:
        The workspace, idle.
    """
    service = ScrapeService(DriverFactories().planner(http_session))
    downloads = FakeDownloadService(http_session, tmp_path / "downloads")
    built = WatchedWorkspace(service, downloads, tmp_path, app_look)
    yield built
    built.close()


class SiteJobs:
    """Jobs for the sample site's pages."""

    @staticmethod
    def listing(sample_site: SampleSite, delay_seconds: float) -> ScrapeJob:
        """A selector job over the three listing pages, following the ``a.next`` link.

        Args:
            sample_site: The running test site.
            delay_seconds: Pause between pages.

        Returns:
            The job, allowed five pages.
        """
        return ScrapeJob(
            start_url=sample_site.url(LISTING_PATH),
            fetch_mode=FetchMode.HTTP,
            extract_mode=ExtractMode.SELECTORS,
            auto_kinds=frozenset(),
            item_selector="article.card",
            fields=LISTING_FIELDS,
            next_page="a.next",
            max_pages=5,
            delay_seconds=delay_seconds,
        )

    @staticmethod
    def links_only(url: str) -> ScrapeJob:
        """A one-page auto-detect job for the links of a page.

        Args:
            url: The page's address.

        Returns:
            The job.
        """
        return ScrapeJob(
            start_url=url,
            fetch_mode=FetchMode.HTTP,
            extract_mode=ExtractMode.AUTO,
            auto_kinds=frozenset({DatasetKind.LINKS}),
            item_selector="",
            fields=(),
            next_page="",
            max_pages=1,
            delay_seconds=MIN_DELAY_SECONDS,
        )


class TestRuns:
    """Analyse and Run against the sample site, from the start to the history."""

    def test_analyse_fills_tabs_chip_and_history(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """Analyse auto-detects one page: tabs per kind, a green chip, one history line."""
        url = sample_site.url(HOME_PATH)
        workspace.url_bar.set_url(url)
        workspace.controller.analyse(url)
        assert not workspace.is_idle()
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        names = [dataset.name for dataset in workspace.results.datasets()]
        assert "Links" in names
        assert "Headings" in names
        tabs = workspace.tab_texts()
        assert tabs[0] == PREVIEW_TAB_TEXT
        assert len(tabs) == len(names) + 1
        assert workspace.chip_text() == ALLOWED_TEXT
        assert workspace.status_word() == STATUS_WORDS[RunStatus.COMPLETED]
        records = workspace.history.records()
        assert len(records) == 1
        assert records[0].status is RunStatus.COMPLETED
        assert records[0].start_url == url
        assert records[0].pages_scraped == 1
        rows = sum(len(dataset.rows) for dataset in workspace.results.datasets())
        assert records[0].row_count == rows

    def test_run_over_three_pages_updates_tabs_page_by_page(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """A selector run shows page 1's records while it goes on and ends with all 12."""
        job = SiteJobs.listing(sample_site, MIN_DELAY_SECONDS)
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.click("runButton")
        qtbot.waitUntil(workspace.has_results, timeout=RUN_TIMEOUT_MS)
        first = workspace.results.datasets()
        assert not workspace.is_idle()
        assert [len(dataset.rows) for dataset in first] == [CARDS_PER_PAGE]
        assert workspace.tab_texts()[1] == f"Records ({CARDS_PER_PAGE})"
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        final = workspace.results.datasets()
        assert len(final) == 1
        titles = [row[1] for row in final[0].rows]
        assert len(titles) == LISTING_PAGES * CARDS_PER_PAGE
        assert len(set(titles)) == len(titles)
        record = workspace.history.records()[0]
        assert record.status is RunStatus.COMPLETED
        assert record.pages_scraped == LISTING_PAGES
        assert record.row_count == LISTING_PAGES * CARDS_PER_PAGE

    def test_disallowed_address_shows_the_refusal(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """A page robots.txt forbids is never requested; the refusal view explains why."""
        url = sample_site.url(STAFF_PATH)
        workspace.url_bar.set_url(url)
        workspace.click("analyseButton")
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert sample_site.hits == ("/robots.txt",)
        assert workspace.results.datasets() == ()
        assert workspace.tab_texts() == [PREVIEW_TAB_TEXT, REFUSED_TAB_TEXT]
        page = workspace.shown_page()
        assert page is not None
        assert page.objectName() == "refusalView"
        rule = page.findChild(QPlainTextEdit, "refusalRule")
        assert isinstance(rule, QPlainTextEdit)
        assert "Disallow: /private/" in rule.toPlainText()
        assert workspace.chip_text() == BLOCKED_TEXT
        assert workspace.status_word() == STATUS_WORDS[RunStatus.BLOCKED]
        assert workspace.history.records()[0].status is RunStatus.BLOCKED

    def test_log_is_kept_across_runs_with_a_separator(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """A second run adds a separator line below the first run's lines."""
        url = sample_site.url(STAFF_PATH)
        for _ in range(2):
            workspace.controller.analyse(url)
            qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        text = workspace.log_text()
        assert text.count(SEPARATOR_TEXT) == 1
        assert text.count(f"Starting at {url}") == 2
        assert text.index("Starting at") < text.index(SEPARATOR_TEXT)
        assert len(workspace.history.records()) == 2


class TestStartAndStop:
    """Refused starts, Stop, and closing the window during a run."""

    def test_bad_settings_start_nothing_and_tell_the_user(
        self, workspace: Workspace, sample_site: SampleSite
    ) -> None:
        """A blank address or a missing item selector starts nothing and says why."""
        workspace.controller.run()
        assert NO_ADDRESS_MESSAGE in workspace.status.currentMessage()
        workspace.controller.analyse("   ")
        job = SiteJobs.listing(sample_site, MIN_DELAY_SECONDS)
        workspace.setup.set_job(replace(job, item_selector=""))
        workspace.url_bar.set_url(job.start_url)
        workspace.controller.run()
        assert NO_ITEM_MESSAGE in workspace.status.currentMessage()
        log = workspace.log_text()
        assert log.count(NO_ADDRESS_MESSAGE) == 2
        assert NO_ITEM_MESSAGE in log
        assert workspace.is_idle()
        assert sample_site.hits == ()
        assert workspace.dialogs.messages == []
        assert workspace.history.records() == ()

    def test_start_during_a_run_is_refused(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """Analyse while a run waits out its delay is refused; the run's tables stay."""
        job = SiteJobs.listing(sample_site, LONG_DELAY_SECONDS)
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.controller.run()
        qtbot.waitUntil(workspace.has_results, timeout=RUN_TIMEOUT_MS)
        workspace.controller.analyse(sample_site.url(HOME_PATH))
        assert workspace.status.currentMessage().endswith(RUN_IN_PROGRESS_MESSAGE)
        assert RUN_IN_PROGRESS_MESSAGE in workspace.log_text()
        assert workspace.results.datasets()[0].name == "Records"
        assert HOME_PATH not in sample_site.hits
        workspace.controller.stop()
        qtbot.waitUntil(workspace.is_idle, timeout=PROMPT_STOP_TIMEOUT_MS)

    def test_stop_during_the_delay_cancels_and_reenables_run(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """Stop cuts a 30 s delay short: status Stopped, Run enabled, page 1 kept."""
        job = SiteJobs.listing(sample_site, LONG_DELAY_SECONDS)
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.controller.run()
        qtbot.waitUntil(workspace.has_results, timeout=RUN_TIMEOUT_MS)
        started = time.monotonic()
        workspace.click("stopButton")
        assert STOP_MESSAGE in workspace.log_text()
        qtbot.waitUntil(workspace.is_idle, timeout=PROMPT_STOP_TIMEOUT_MS)
        assert time.monotonic() - started < PROMPT_STOP_SECONDS
        assert workspace.status_word() == STATUS_WORDS[RunStatus.CANCELLED]
        assert [len(dataset.rows) for dataset in workspace.results.datasets()] == [CARDS_PER_PAGE]
        assert workspace.history.records()[0].status is RunStatus.CANCELLED

    def test_live_badge_goes_when_the_run_is_stopped(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot, tmp_path: Path
    ) -> None:
        """A picture during the run shows "Live"; once the run has stopped the badge is gone."""
        job = SiteJobs.listing(sample_site, LONG_DELAY_SECONDS)
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.controller.run()
        qtbot.waitUntil(workspace.has_results, timeout=RUN_TIMEOUT_MS)
        frame = PreviewFrame(job.start_url, 1, FrameStage.LOADING, self._png(tmp_path), 0)
        workspace.signals.frame_captured.emit(frame)
        qtbot.waitUntil(workspace.is_live, timeout=RUN_TIMEOUT_MS)
        workspace.controller.stop()
        qtbot.waitUntil(workspace.is_idle, timeout=PROMPT_STOP_TIMEOUT_MS)
        assert workspace.status_word() == STATUS_WORDS[RunStatus.CANCELLED]
        assert not workspace.is_live()

    def test_closing_the_window_stops_the_run(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """Closing during a run's delay stops it and leaves no thread running."""
        job = SiteJobs.listing(sample_site, LONG_DELAY_SECONDS)
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.controller.run()
        qtbot.waitUntil(workspace.has_results, timeout=RUN_TIMEOUT_MS)
        started = time.monotonic()
        assert workspace.window.close()
        assert not workspace.runner.isRunning()
        assert time.monotonic() - started < PROMPT_STOP_SECONDS

    def test_closing_hides_the_window_before_waiting(
        self, watched_workspace: WatchedWorkspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """Closing during a slow run hides the window first, then waits for the thread."""
        workspace = watched_workspace
        workspace.window.show()
        qtbot.waitExposed(workspace.window)
        job = SiteJobs.listing(sample_site, LONG_DELAY_SECONDS)
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.controller.run()
        qtbot.waitUntil(workspace.has_results, timeout=RUN_TIMEOUT_MS)
        assert workspace.window.close()
        assert workspace.watching_runner.visible_at_wait[:1] == [False]
        assert not workspace.runner.isRunning()

    def test_shutdown_without_a_run_returns_at_once(self, workspace: Workspace) -> None:
        """Shutting down an idle workspace neither blocks nor logs anything."""
        workspace.controller.shutdown()
        assert not workspace.runner.isRunning()
        assert workspace.log_text().splitlines() == [workspace.first_log_line()]

    def test_unexpected_error_is_reported(
        self, failing_workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """A bug ending the run: error line, Failed status, message box, Run enabled."""
        failing_workspace.controller.analyse(sample_site.url(HOME_PATH))
        qtbot.waitUntil(failing_workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        titles = [title for title, _ in failing_workspace.dialogs.messages]
        assert titles == [UNEXPECTED_ERROR_TITLE]
        assert BUG_TEXT in failing_workspace.dialogs.messages[0][1]
        assert "KeyError" in failing_workspace.log_text()
        assert failing_workspace.status_word() == STATUS_WORDS[RunStatus.FAILED]
        failing_workspace.controller.analyse(sample_site.url(HOME_PATH))
        qtbot.waitUntil(failing_workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert failing_workspace.status_word() == STATUS_WORDS[RunStatus.COMPLETED]

    @staticmethod
    def _png(folder: Path) -> bytes:
        """Encode a small real picture as PNG through a file in the test's folder."""
        image = QImage(PICTURE_WIDTH, PICTURE_HEIGHT, QImage.Format.Format_RGB32)
        image.fill(QColor(Qt.GlobalColor.darkCyan))
        path = folder / PICTURE_FILE_NAME
        assert image.save(str(path))
        return path.read_bytes()


class TestRunFeedback:
    """What the window shows and allows from pressing Run until the run has ended."""

    def test_status_says_starting_until_the_first_report(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """Right after Run the status bar says "Starting…", never "Ready"."""
        workspace.url_bar.set_url(sample_site.url(HOME_PATH))
        workspace.click("runButton")
        assert workspace.status_word() == STARTING_TEXT
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.status_word() == STATUS_WORDS[RunStatus.COMPLETED]

    def test_analyse_enter_and_export_are_off_during_a_run(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """During a run Analyse, Enter and export are off; afterwards they work again."""
        job = SiteJobs.listing(sample_site, LONG_DELAY_SECONDS)
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.click("runButton")
        qtbot.waitUntil(workspace.has_results, timeout=RUN_TIMEOUT_MS)
        assert not workspace.is_enabled("analyseButton")
        assert not any(workspace.is_enabled(name) for name in EXPORT_BUTTON_NAMES)
        with qtbot.assertNotEmitted(workspace.url_bar.analyse_requested):
            QTest.keyClick(workspace.address_field(), Qt.Key.Key_Return)
        assert RUN_IN_PROGRESS_MESSAGE not in workspace.log_text()
        workspace.click("stopButton")
        qtbot.waitUntil(workspace.is_idle, timeout=PROMPT_STOP_TIMEOUT_MS)
        assert workspace.is_enabled("analyseButton")
        assert all(workspace.is_enabled(name) for name in EXPORT_BUTTON_NAMES)

    def test_run_without_data_leaves_export_off(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """A refused run ends with nothing to export, so the buttons stay off."""
        workspace.url_bar.set_url(sample_site.url(STAFF_PATH))
        workspace.click("analyseButton")
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.is_enabled("analyseButton")
        assert not any(workspace.is_enabled(name) for name in EXPORT_BUTTON_NAMES)

    def test_blank_analyse_tells_the_user(self, workspace: Workspace) -> None:
        """Analyse with an empty address says what is missing, as Run does."""
        workspace.click("analyseButton")
        assert NO_ADDRESS_MESSAGE in workspace.status.currentMessage()
        assert NO_ADDRESS_MESSAGE in workspace.log_text()
        assert workspace.history.records() == ()

    def test_address_without_a_scheme_gets_https(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """``host/page`` runs as ``https://host/page``, which the address bar then shows."""
        typed = sample_site.url(HOME_PATH).removeprefix("http://")
        workspace.url_bar.set_url(typed)
        workspace.click("runButton")
        assert workspace.url_bar.url() == f"https://{typed}"
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert [record.start_url for record in workspace.history.records()] == [f"https://{typed}"]

    def test_analyse_completes_the_address_too(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """Analyse from the bar completes the address in the bar in the same way."""
        typed = sample_site.url(HOME_PATH).removeprefix("http://")
        workspace.url_bar.set_url(typed)
        workspace.click("analyseButton")
        assert workspace.url_bar.url() == f"https://{typed}"
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)

    @pytest.mark.parametrize("address", ["ftp://example.com/file.txt", "mailto:me@example.com"])
    def test_other_schemes_start_nothing(
        self, workspace: Workspace, sample_site: SampleSite, address: str
    ) -> None:
        """An address of another scheme is refused in plain words and leaves no history."""
        workspace.url_bar.set_url(address)
        workspace.click("runButton")
        workspace.controller.analyse(address)
        assert "http:// or https://" in workspace.status.currentMessage()
        assert workspace.log_text().count("http:// or https://") == 2
        assert workspace.url_bar.url() == address
        assert workspace.is_idle()
        assert workspace.history.records() == ()
        assert sample_site.hits == ()

    def test_enter_another_address_focuses_the_field(
        self, workspace: Workspace, qtbot: QtBot
    ) -> None:
        """The refusal's "Enter another address" selects the address for typing over."""
        address = "https://example.com/private/report"
        workspace.window.show()
        qtbot.waitExposed(workspace.window)
        workspace.window.activateWindow()
        workspace.url_bar.set_url(address)
        verdict = RobotsVerdict(address, False, "https://example.com/robots.txt", "Disallow: /")
        workspace.results.show_refusal(verdict)
        workspace.click("anotherAddressButton")
        field = workspace.address_field()
        qtbot.waitUntil(field.hasFocus)
        assert field.selectedText() == address


class TestExport:
    """Export through the stand-in asker into the test's export folder."""

    @pytest.mark.parametrize("export_format", list(ExportFormat))
    def test_each_format_writes_inside_the_export_folder(
        self, workspace: Workspace, export_format: ExportFormat
    ) -> None:
        """Every format writes its files under the export root and names them in the log."""
        root = workspace.exports.root
        workspace.results.show_datasets(SHOWN_DATASETS)
        workspace.dialogs.export_path = root / f"books.{export_format.value}"
        workspace.controller.export(export_format)
        written = sorted(path for path in root.rglob("*") if path.is_file())
        assert written
        assert all(path.is_relative_to(root) for path in written)
        assert workspace.dialogs.export_folders == [root]
        assert workspace.dialogs.messages == []
        log = workspace.log_text()
        assert all(path.name in log for path in written)

    def test_export_button_exports(self, workspace: Workspace) -> None:
        """Pressing CSV asks where to save and writes one file per dataset."""
        root = workspace.exports.root
        workspace.results.show_datasets(SHOWN_DATASETS)
        workspace.dialogs.export_path = root / "books.csv"
        workspace.click("exportCsvButton")
        assert sorted(path.name for path in root.iterdir()) == [
            "books-Links.csv",
            "books-Records.csv",
        ]

    def test_target_outside_the_export_folder_is_refused(
        self, workspace: Workspace, tmp_path: Path
    ) -> None:
        """A file chosen outside the export folder is not written; the user is told where."""
        outside = tmp_path / "outside.csv"
        workspace.results.show_datasets(SHOWN_DATASETS)
        workspace.dialogs.export_path = outside
        workspace.controller.export(ExportFormat.CSV)
        assert not outside.exists()
        assert len(workspace.dialogs.messages) == 1
        title, text = workspace.dialogs.messages[0]
        assert title == EXPORT_FAILED_TITLE
        assert str(workspace.exports.root) in text

    def test_nothing_to_export_tells_the_user(self, workspace: Workspace) -> None:
        """With no tables shown, the user is told and nothing is asked."""
        workspace.controller.export(ExportFormat.JSON)
        assert [title for title, _ in workspace.dialogs.messages] == [NOTHING_TO_EXPORT_TITLE]
        assert workspace.dialogs.export_folders == []

    def test_cancelled_question_writes_nothing(self, workspace: Workspace) -> None:
        """Cancelling the save dialog writes no file and shows no message."""
        workspace.results.show_datasets(SHOWN_DATASETS)
        workspace.controller.export(ExportFormat.XLSX)
        assert list(workspace.exports.root.iterdir()) == []
        assert workspace.dialogs.messages == []


class TestRecipesAndHeader:
    """Save and open recipes, the history button and the theme button."""

    def test_save_then_open_round_trips(
        self, workspace: Workspace, sample_site: SampleSite
    ) -> None:
        """A saved recipe opened later restores the settings, the address and the name."""
        job = SiteJobs.listing(sample_site, MIN_DELAY_SECONDS)
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.dialogs.recipe_name = "listing pages"
        workspace.click("saveRecipeButton")
        assert workspace.recipes.names() == ("listing pages",)
        assert workspace.dialogs.name_suggestions == ["127-0-0-1"]
        assert self._header(workspace) == "listing pages"
        workspace.setup.set_job(SiteJobs.links_only(sample_site.url(HOME_PATH)))
        workspace.url_bar.set_url(sample_site.url(HOME_PATH))
        workspace.window.set_recipe_name("")
        workspace.dialogs.recipe_to_open = "listing pages"
        workspace.click("openRecipeButton")
        assert workspace.setup.job(workspace.url_bar.url()) == job
        assert workspace.url_bar.url() == job.start_url
        assert self._header(workspace) == "listing pages"
        assert "Opened the recipe" in workspace.log_text()
        workspace.controller.save_recipe()
        assert workspace.dialogs.name_suggestions[-1] == "listing pages"

    def test_header_marks_a_run_with_other_settings_as_edited(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """A run whose settings differ from the recipe's shows "(edited)" until saved."""
        job = SiteJobs.listing(sample_site, MIN_DELAY_SECONDS)
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.dialogs.recipe_name = "listing pages"
        workspace.controller.save_recipe()
        workspace.setup.set_job(replace(job, max_pages=1))
        workspace.controller.run()
        assert workspace.header() == "listing pages (edited)"
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        workspace.controller.save_recipe()
        assert workspace.header() == "listing pages"
        workspace.controller.run()
        assert workspace.header() == "listing pages"
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)

    def test_opening_the_recipe_shows_the_plain_name(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """Opening the recipe after an edited run shows its plain name again."""
        job = SiteJobs.listing(sample_site, MIN_DELAY_SECONDS)
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.dialogs.recipe_name = "listing pages"
        workspace.controller.save_recipe()
        workspace.url_bar.set_url(sample_site.url(HOME_PATH))
        workspace.controller.run()
        assert workspace.header() == "listing pages (edited)"
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        workspace.dialogs.recipe_to_open = "listing pages"
        workspace.controller.open_recipe()
        assert workspace.header() == "listing pages"

    def test_analyse_does_not_mark_the_recipe_edited(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """Analyse runs its own fixed job, so the recipe's settings are not changed by it."""
        job = SiteJobs.listing(sample_site, MIN_DELAY_SECONDS)
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.dialogs.recipe_name = "listing pages"
        workspace.controller.save_recipe()
        workspace.click("analyseButton")
        assert workspace.header() == "listing pages"
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)

    def test_bad_recipe_name_is_refused(
        self, workspace: Workspace, sample_site: SampleSite
    ) -> None:
        """A name that is not file-safe saves nothing and says why; a cancel says nothing."""
        workspace.url_bar.set_url(sample_site.url(HOME_PATH))
        workspace.dialogs.recipe_name = "bad/name"
        workspace.controller.save_recipe()
        assert [title for title, _ in workspace.dialogs.messages] == [SAVE_FAILED_TITLE]
        assert "bad/name" in workspace.dialogs.messages[0][1]
        workspace.dialogs.recipe_name = None
        workspace.controller.save_recipe()
        assert len(workspace.dialogs.messages) == 1
        assert workspace.recipes.names() == ()
        assert self._header(workspace) == NO_RECIPE_TEXT

    def test_bad_settings_are_not_saved(self, workspace: Workspace) -> None:
        """Without an address there is no job to save; the user is told and not asked."""
        workspace.dialogs.recipe_name = "never"
        workspace.controller.save_recipe()
        assert workspace.dialogs.messages == [(SAVE_FAILED_TITLE, NO_ADDRESS_MESSAGE)]
        assert workspace.dialogs.name_suggestions == []

    def test_cancelled_open_changes_nothing(self, workspace: Workspace) -> None:
        """Cancelling the recipe dialog leaves the panels and the header alone."""
        workspace.url_bar.set_url("https://example.com/")
        workspace.click("openRecipeButton")
        assert workspace.url_bar.url() == "https://example.com/"
        assert self._header(workspace) == NO_RECIPE_TEXT

    def test_history_button_shows_the_history(self, workspace: Workspace) -> None:
        """Pressing History asks the dialogs to show it."""
        workspace.click("historyButton")
        assert workspace.dialogs.history_shown == 1

    def test_theme_toggles(self, workspace: Workspace) -> None:
        """The theme switches to dark and, through the header button, back to light."""
        assert self._theme(workspace) is Theme.LIGHT
        workspace.controller.toggle_theme()
        assert self._theme(workspace) is Theme.DARK
        workspace.click("themeButton")
        assert self._theme(workspace) is Theme.LIGHT

    @staticmethod
    def _theme(workspace: Workspace) -> Theme:
        """The theme the workspace's theme manager has applied."""
        return workspace.theme.theme

    @staticmethod
    def _header(workspace: Workspace) -> str:
        """The recipe name the header shows."""
        label = workspace.window.findChild(QLabel, "recipeName")
        assert isinstance(label, QLabel)
        return label.text()


class LabelProbe:
    """Tells, for ``waitUntil``, whether the status bar's page label reads a given text."""

    def __init__(self, workspace: Workspace, text: str) -> None:
        """Watch the page label of one workspace.

        Args:
            workspace: The workspace whose status bar is read.
            text: The text waited for, such as "File 3 of 3".
        """
        self._workspace: Final[Workspace] = workspace
        self._text: Final[str] = text

    def reads(self) -> bool:
        """Tell whether the label reads the text.

        Returns:
            True once it does.
        """
        return self._workspace.label_text("pageLabel") == self._text


class TestSaveFiles:
    """"Save files": when it works, how it starts and stops, and what it leaves behind."""

    def test_button_follows_the_dataset_in_view(self, workspace: Workspace) -> None:
        """The button works on a tab with addresses only, and follows tab changes."""
        assert not workspace.is_enabled(SAVE_BUTTON)
        workspace.results.show_datasets((IMAGES, HEADINGS))
        assert workspace.is_enabled(SAVE_BUTTON)
        workspace.select_tab(2)
        assert not workspace.is_enabled(SAVE_BUTTON)
        workspace.select_tab(0)
        assert workspace.results.current_dataset() is None
        workspace.select_tab(1)
        assert workspace.is_enabled(SAVE_BUTTON)

    def test_button_is_off_for_empty_results_and_the_refusal(self, workspace: Workspace) -> None:
        """A dataset without rows, the empty state and the refusal give nothing to save."""
        workspace.results.show_datasets((NO_IMAGES,))
        assert not workspace.is_enabled(SAVE_BUTTON)
        workspace.results.clear()
        assert not workspace.is_enabled(SAVE_BUTTON)
        verdict = RobotsVerdict(GALLERY, False, "https://example.com/robots.txt", "Disallow: /")
        workspace.results.show_refusal(verdict)
        assert not workspace.is_enabled(SAVE_BUTTON)

    def test_no_table_in_view_starts_nothing(self, workspace: Workspace) -> None:
        """Without a dataset in view the user is told, and the service is not asked."""
        workspace.controller.download_files()
        assert NO_TABLE_MESSAGE in workspace.status.currentMessage()
        assert NO_TABLE_MESSAGE in workspace.log_text()
        workspace.results.show_datasets((NO_IMAGES,))
        workspace.controller.download_files()
        assert workspace.log_text().count(NO_TABLE_MESSAGE) == 2
        assert workspace.downloads.calls == []
        assert workspace.is_idle()

    def test_table_without_addresses_starts_nothing(self, workspace: Workspace) -> None:
        """A table with no column of web addresses is refused in plain words."""
        workspace.results.show_datasets((HEADINGS,))
        workspace.controller.download_files()
        message = NO_ADDRESS_COLUMN_MESSAGE.format(name="Headings")
        assert message in workspace.status.currentMessage()
        assert message in workspace.log_text()
        assert workspace.downloads.calls == []
        assert workspace.dialogs.column_questions == []

    def test_one_address_column_starts_at_once(self, workspace: Workspace, qtbot: QtBot) -> None:
        """With one column of addresses, pressing the button saves its files without a question."""
        workspace.results.show_datasets((IMAGES,))
        workspace.click(SAVE_BUTTON)
        assert not workspace.is_idle()
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.dialogs.column_questions == []
        assert workspace.downloads.calls == [("Images", "src")]
        assert workspace.downloads.limits_used == [(MAX_DOWNLOAD_FILES, MAX_DOWNLOAD_BYTES)]

    def test_several_address_columns_ask_which_one(
        self, workspace: Workspace, qtbot: QtBot
    ) -> None:
        """Several columns are offered to the user; a cancel starts nothing."""
        workspace.results.show_datasets((PRODUCTS,))
        workspace.controller.download_files()
        assert workspace.dialogs.column_questions == [("link", "picture")]
        assert workspace.downloads.calls == []
        assert workspace.is_idle()
        assert workspace.log_text().splitlines() == [workspace.first_log_line()]
        workspace.dialogs.download_column = "picture"
        workspace.controller.download_files()
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.downloads.calls == [("Records", "picture")]
        assert workspace.results.datasets()[0].columns[-1] == "file"

    def test_panels_run_while_saving_and_stop_ends_it(
        self, workspace: Workspace, qtbot: QtBot
    ) -> None:
        """While saving, only Stop works and the bar counts files; Stop ends it at once."""
        workspace.results.show_datasets((IMAGES,))
        workspace.status.show_rows(len(PICTURES))
        workspace.downloads.hold = True
        workspace.click(SAVE_BUTTON)
        assert workspace.status_word() == "Saving files"
        qtbot.waitUntil(workspace.is_saving, timeout=RUN_TIMEOUT_MS)
        qtbot.waitUntil(LabelProbe(workspace, LAST_FILE_TEXT).reads, timeout=RUN_TIMEOUT_MS)
        assert workspace.label_text("rowLabel") == "3 rows"
        for name in ("runButton", "analyseButton", SAVE_BUTTON, *EXPORT_BUTTON_NAMES):
            assert not workspace.is_enabled(name), name
        assert workspace.is_enabled("stopButton")
        started = time.monotonic()
        workspace.click("stopButton")
        assert DOWNLOAD_STOP_MESSAGE in workspace.log_text()
        qtbot.waitUntil(workspace.is_idle, timeout=PROMPT_STOP_TIMEOUT_MS)
        assert time.monotonic() - started < PROMPT_STOP_SECONDS
        assert workspace.status_word() == "Stopped"
        assert workspace.label_text("rowLabel") == "3 rows"
        for name in ("runButton", "analyseButton", SAVE_BUTTON, *EXPORT_BUTTON_NAMES):
            assert workspace.is_enabled(name), name

    def test_end_shows_the_file_column_in_the_same_tab_and_exports_it(
        self, workspace: Workspace, qtbot: QtBot
    ) -> None:
        """The replaced dataset keeps its tab, shows ``file``, and the next export has it."""
        workspace.results.show_datasets((HEADINGS, IMAGES))
        workspace.select_tab(2)
        workspace.click(SAVE_BUTTON)
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.tab_texts() == [PREVIEW_TAB_TEXT, "Headings (1)", "Images (3)"]
        shown = workspace.results.current_dataset()
        assert shown is not None
        assert shown.columns == ("page_url", "src", "alt", "file")
        assert workspace.results.datasets()[0] == HEADINGS
        assert workspace.status_word() == "Files saved"
        assert workspace.label_text("pageLabel") == "3 files"
        message = f"Saved 3 of 3 files to {workspace.downloads.root / 'download-1'}."
        assert workspace.note() == message
        assert workspace.log_text().count(message) == 1
        root = workspace.exports.root
        workspace.dialogs.export_path = root / DOWNLOAD_EXPORT_NAME
        workspace.click("exportCsvButton")
        with (root / "saved-Images.csv").open(encoding="utf-8-sig", newline="") as handle:
            table = list(csv.reader(handle))
        assert table[0] == ["page_url", "src", "alt", "file"]
        assert table[1][3] == shown.rows[0][3] != ""

    def test_a_download_is_not_a_run(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """Saving files leaves the history and the recipe name alone."""
        job = SiteJobs.listing(sample_site, MIN_DELAY_SECONDS)
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.dialogs.recipe_name = "listing pages"
        workspace.controller.save_recipe()
        workspace.results.show_datasets((IMAGES,))
        workspace.controller.download_files()
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.history.records() == ()
        assert workspace.header() == "listing pages"

    def test_nothing_saved_is_said_so(self, workspace: Workspace, qtbot: QtBot) -> None:
        """A download that saved no file says "No files saved" and warns in the log."""
        workspace.results.show_datasets((IMAGES,))
        workspace.downloads.saved = 0
        workspace.controller.download_files()
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.status_word() == "No files saved"
        assert "WARNING" in workspace.log_text().splitlines()[-1]

    def test_unexpected_error_returns_to_idle(
        self, workspace: Workspace, qtbot: QtBot
    ) -> None:
        """A bug ending the download: message box, Failed, table unchanged, saving works again."""
        workspace.results.show_datasets((IMAGES,))
        workspace.downloads.failures_left = 1
        workspace.controller.download_files()
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert [title for title, _ in workspace.dialogs.messages] == [UNEXPECTED_DOWNLOAD_TITLE]
        assert DOWNLOAD_BUG_TEXT in workspace.dialogs.messages[0][1]
        assert "KeyError" in workspace.log_text()
        assert workspace.status_word() == "Failed"
        assert workspace.results.datasets() == (IMAGES,)
        assert workspace.is_enabled(SAVE_BUTTON)
        assert all(workspace.is_enabled(name) for name in EXPORT_BUTTON_NAMES)
        workspace.controller.download_files()
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.status_word() == "Files saved"

    def test_no_run_starts_while_saving(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """Run and Analyse during a download are refused, and no page is requested."""
        workspace.results.show_datasets((IMAGES,))
        workspace.downloads.hold = True
        workspace.controller.download_files()
        qtbot.waitUntil(workspace.is_saving, timeout=RUN_TIMEOUT_MS)
        workspace.controller.analyse(sample_site.url(HOME_PATH))
        assert workspace.status.currentMessage().endswith(DOWNLOAD_IN_PROGRESS_MESSAGE)
        workspace.url_bar.set_url(sample_site.url(HOME_PATH))
        workspace.controller.run()
        assert workspace.log_text().count(DOWNLOAD_IN_PROGRESS_MESSAGE) == 2
        workspace.controller.download_files()
        assert workspace.downloads.calls == [("Images", "src")]
        assert sample_site.hits == ()
        workspace.controller.stop()
        qtbot.waitUntil(workspace.is_idle, timeout=PROMPT_STOP_TIMEOUT_MS)
        assert workspace.history.records() == ()

    def test_no_download_starts_during_a_run(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """During a run the button is off and a download asked for is refused."""
        job = SiteJobs.listing(sample_site, LONG_DELAY_SECONDS)
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.controller.run()
        qtbot.waitUntil(workspace.has_results, timeout=RUN_TIMEOUT_MS)
        workspace.results.show_datasets((IMAGES,))
        assert not workspace.is_enabled(SAVE_BUTTON)
        workspace.controller.download_files()
        assert workspace.status.currentMessage().endswith(RUN_BEFORE_DOWNLOAD_MESSAGE)
        assert workspace.downloads.calls == []
        workspace.controller.stop()
        qtbot.waitUntil(workspace.is_idle, timeout=PROMPT_STOP_TIMEOUT_MS)

    def test_progress_goes_to_pages_in_a_run_and_files_in_a_download(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """The same progress signal counts pages during a run and files during a download."""
        job = SiteJobs.listing(sample_site, LONG_DELAY_SECONDS)
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.controller.run()
        qtbot.waitUntil(workspace.has_results, timeout=RUN_TIMEOUT_MS)
        workspace.signals.progress_changed.emit(2, 5)
        qtbot.waitUntil(LabelProbe(workspace, "Page 2 of 5").reads, timeout=RUN_TIMEOUT_MS)
        workspace.controller.stop()
        qtbot.waitUntil(workspace.is_idle, timeout=PROMPT_STOP_TIMEOUT_MS)
        workspace.results.show_datasets((IMAGES,))
        workspace.downloads.hold = True
        workspace.controller.download_files()
        qtbot.waitUntil(LabelProbe(workspace, LAST_FILE_TEXT).reads, timeout=RUN_TIMEOUT_MS)
        workspace.signals.progress_changed.emit(2, 3)
        qtbot.waitUntil(LabelProbe(workspace, "File 2 of 3").reads, timeout=RUN_TIMEOUT_MS)
        assert workspace.status_word() == "Saving files"
        workspace.controller.stop()
        qtbot.waitUntil(workspace.is_idle, timeout=PROMPT_STOP_TIMEOUT_MS)

    def test_run_download_run_keeps_the_log_and_rebuilds_the_results(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """A download after a run gets a separator; the next run's tables have no file column."""
        url = sample_site.url(HOME_PATH)
        workspace.controller.analyse(url)
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        names = [dataset.name for dataset in workspace.results.datasets()]
        workspace.select_tab(1 + names.index("Links"))
        assert workspace.is_enabled(SAVE_BUTTON)
        workspace.click(SAVE_BUTTON)
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.downloads.calls == [("Links", "url")]
        links = workspace.results.current_dataset()
        assert links is not None and links.columns[-1] == "file"
        assert workspace.log_text().count(DOWNLOAD_SEPARATOR_TEXT) == 1
        workspace.controller.analyse(url)
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.log_text().count(SEPARATOR_TEXT) == 1
        assert all("file" not in dataset.columns for dataset in workspace.results.datasets())
        assert len(workspace.history.records()) == 2

    def test_closing_the_window_stops_the_download(
        self, workspace: Workspace, qtbot: QtBot
    ) -> None:
        """Closing while files are being saved stops at once and leaves no thread running."""
        workspace.results.show_datasets((IMAGES,))
        workspace.downloads.hold = True
        workspace.controller.download_files()
        qtbot.waitUntil(workspace.is_saving, timeout=RUN_TIMEOUT_MS)
        started = time.monotonic()
        assert workspace.window.close()
        assert not workspace.download_runner.isRunning()
        assert time.monotonic() - started < PROMPT_STOP_SECONDS


class TestRunInView:
    """What comes into view as a run starts and ends, and how a Chrome failure is told."""

    def test_chrome_run_shows_the_preview_and_names_the_remedy(
        self, workspace: Workspace, sample_site: SampleSite, factories: DriverFactories, qtbot: QtBot
    ) -> None:
        """"Chrome, shown here" brings Live preview into view; without Chrome the fix is named."""
        workspace.choose_fetch_mode(FetchMode.BROWSER)
        workspace.show_pictures(True)
        workspace.controller.analyse(sample_site.url(HOME_PATH))
        assert workspace.shown_page() is workspace.preview
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert factories.hidden.create_count == 1
        assert factories.window.create_count == 0
        assert workspace.status_word() == STATUS_WORDS[RunStatus.FAILED]
        assert workspace.note().endswith(CHROME_REMEDY)
        lines = workspace.log_text().splitlines()
        assert "Chrome" in lines[-2] and lines[-1].endswith(CHROME_REMEDY)
        assert "WARNING" in lines[-1]
        assert [record.status for record in workspace.history.records()] == [RunStatus.FAILED]
        assert workspace.downloads.calls == []

    def test_chrome_in_its_own_window_reaches_the_window_factory(
        self, workspace: Workspace, sample_site: SampleSite, factories: DriverFactories, qtbot: QtBot
    ) -> None:
        """Analyse with "Chrome, in its own window" asks the window factory for the browser."""
        workspace.choose_fetch_mode(FetchMode.BROWSER_WINDOW)
        workspace.url_bar.set_url(sample_site.url(HOME_PATH))
        workspace.click("analyseButton")
        assert workspace.shown_page() is workspace.preview
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert (factories.window.create_count, factories.hidden.create_count) == (1, 0)
        assert CHROME_REMEDY in workspace.note()

    def test_closed_chrome_window_says_so_instead_of_install(
        self, prepared_workspace: Workspace, prepared_service: PreparedService, qtbot: QtBot
    ) -> None:
        """A first page lost because the Chrome window was closed names Run, not installing."""
        prepared_service.status = RunStatus.FAILED
        prepared_service.pages = 0
        prepared_service.message = SESSION_GONE_MESSAGE
        prepared_workspace.choose_fetch_mode(FetchMode.BROWSER_WINDOW)
        prepared_workspace.controller.analyse(GALLERY)
        qtbot.waitUntil(prepared_workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert prepared_workspace.note().endswith(CHROME_CLOSED_REMEDY)
        assert CHROME_REMEDY not in prepared_workspace.note()
        lines = prepared_workspace.log_text().splitlines()
        assert "WARNING" in lines[-1] and lines[-1].endswith(CHROME_CLOSED_REMEDY)
        assert CHROME_REMEDY not in prepared_workspace.log_text()

    @pytest.mark.parametrize("words", CHROME_GONE_WORDS)
    def test_every_gone_word_means_a_closed_window(
        self,
        prepared_workspace: Workspace,
        prepared_service: PreparedService,
        qtbot: QtBot,
        words: str,
    ) -> None:
        """Each of the declared words, in any letter case, gives the closed-window advice."""
        prepared_service.status = RunStatus.FAILED
        prepared_service.pages = 0
        prepared_service.message = f"BrowserError: Chrome failed: {words.upper()}"
        prepared_workspace.choose_fetch_mode(FetchMode.BROWSER)
        prepared_workspace.controller.analyse(GALLERY)
        qtbot.waitUntil(prepared_workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert prepared_workspace.note().endswith(CHROME_CLOSED_REMEDY)

    def test_chrome_that_cannot_start_still_names_the_install_advice(
        self, prepared_workspace: Workspace, prepared_service: PreparedService, qtbot: QtBot
    ) -> None:
        """A Chrome failure without any of the gone words keeps "Fast, no browser" or install."""
        prepared_service.status = RunStatus.FAILED
        prepared_service.pages = 0
        prepared_service.message = NO_CHROME_MESSAGE
        prepared_workspace.choose_fetch_mode(FetchMode.BROWSER)
        prepared_workspace.controller.analyse(GALLERY)
        qtbot.waitUntil(prepared_workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert prepared_workspace.note().endswith(CHROME_REMEDY)
        assert CHROME_CLOSED_REMEDY not in prepared_workspace.log_text()

    def test_window_closed_on_a_later_page_says_so_too(
        self, prepared_workspace: Workspace, prepared_service: PreparedService, qtbot: QtBot
    ) -> None:
        """Closing the Chrome window after the first page gives the closed-window advice."""
        prepared_service.status = RunStatus.FAILED
        prepared_service.pages = 1
        prepared_service.message = SESSION_GONE_MESSAGE
        prepared_workspace.choose_fetch_mode(FetchMode.BROWSER_WINDOW)
        prepared_workspace.controller.analyse(GALLERY)
        qtbot.waitUntil(prepared_workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert prepared_workspace.note().endswith(CHROME_CLOSED_REMEDY)

    def test_gone_words_without_chrome_give_no_advice(
        self, prepared_workspace: Workspace, prepared_service: PreparedService, qtbot: QtBot
    ) -> None:
        """A "Fast, no browser" run failing with such words is not blamed on a Chrome window."""
        prepared_service.status = RunStatus.FAILED
        prepared_service.pages = 0
        prepared_service.message = "FetchError: the server disconnected"
        prepared_workspace.controller.analyse(GALLERY)
        qtbot.waitUntil(prepared_workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert CHROME_CLOSED_REMEDY not in prepared_workspace.note()
        assert CHROME_REMEDY not in prepared_workspace.note()

    def test_plain_http_failure_names_no_chrome_remedy(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """A page that cannot be fetched over HTTP is not blamed on Chrome."""
        workspace.controller.analyse(sample_site.url("/missing-page.html"))
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.status_word() == STATUS_WORDS[RunStatus.FAILED]
        assert CHROME_REMEDY not in workspace.note()
        assert CHROME_REMEDY not in workspace.log_text()

    def test_plain_http_run_leaves_the_tab_in_view_alone_at_the_start(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """"Fast, no browser" shows no pictures, so the preview is not brought into view."""
        workspace.controller.analyse(sample_site.url(HOME_PATH))
        assert workspace.shown_page() is not workspace.preview
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)

    def test_run_ending_with_data_shows_the_first_table(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """Watching the preview when a run ends with data brings its first table into view."""
        workspace.select_tab(0)
        workspace.controller.analyse(sample_site.url(HOME_PATH))
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        shown = workspace.results.current_dataset()
        assert shown is not None
        assert shown == workspace.results.datasets()[0]

    def test_table_in_view_stays_in_view(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """A user looking at another table when the run ends keeps looking at it."""
        url = sample_site.url(HOME_PATH)
        workspace.controller.analyse(url)
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        names = [dataset.name for dataset in workspace.results.datasets()]
        workspace.select_tab(1 + names.index("Headings"))
        workspace.controller.analyse(url)
        qtbot.waitUntil(workspace.has_results, timeout=RUN_TIMEOUT_MS)
        workspace.select_tab(1 + names.index("Headings"))
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        shown = workspace.results.current_dataset()
        assert shown is not None and shown.name == "Headings"


class TestPicturesAfterARun:
    """The pictures of a good run's Images table are fetched by themselves, and only then."""

    def test_good_run_fetches_and_shows_the_pictures(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """After Analyse the Images table's ``src`` files are saved and shown as pictures."""
        workspace.show_pictures(True)
        workspace.downloads.pictures = True
        workspace.select_tab(0)
        workspace.controller.analyse(sample_site.url(HOME_PATH))
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.downloads.calls == [("Images", "src")]
        assert workspace.downloads.limits_used == [(MAX_AUTO_PICTURES, MAX_AUTO_PICTURE_BYTES)]
        shown = workspace.results.current_dataset()
        assert shown is not None and shown.name == "Images"
        assert shown.columns[-1] == "file"
        assert workspace.status_word() == "Files saved"
        tables = workspace.window.findChildren(QTableView, "datasetTable")
        visible = [table for table in tables if table.isVisibleTo(workspace.window)]
        assert len(visible) == 1
        model = visible[0].model()
        assert isinstance(model, DatasetTableModel)
        assert model.picture_columns() == (len(shown.columns) - 1,)
        picture = model.data(model.index(0, len(shown.columns) - 1), DECORATION_ROLE)
        assert isinstance(picture, QPixmap) and not picture.isNull()
        assert [record.status for record in workspace.history.records()] == [RunStatus.COMPLETED]

    def test_run_summary_then_the_pictures_line_in_the_log(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """The run's own last line stays, then the separator, then "Fetching the pictures"."""
        workspace.show_pictures(True)
        workspace.controller.analyse(sample_site.url(HOME_PATH))
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        lines = workspace.log_text().splitlines()
        separator = next(index for index, line in enumerate(lines) if DOWNLOAD_SEPARATOR_TEXT in line)
        assert "Finished" in lines[separator - 1] or "page" in lines[separator - 1]
        assert lines[separator + 1].endswith(PICTURES_MESSAGE)
        assert workspace.log_text().count(PICTURES_MESSAGE) == 1

    def test_history_is_written_before_and_stop_ends_the_pictures(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """While the pictures are fetched the run is in the history, and Stop ends the fetching."""
        workspace.show_pictures(True)
        workspace.downloads.hold = True
        workspace.controller.analyse(sample_site.url(HOME_PATH))
        qtbot.waitUntil(workspace.is_saving, timeout=RUN_TIMEOUT_MS)
        assert len(workspace.history.records()) == 1
        assert not workspace.is_enabled("runButton")
        assert workspace.is_enabled("stopButton")
        workspace.click("stopButton")
        assert DOWNLOAD_STOP_MESSAGE in workspace.log_text()
        qtbot.waitUntil(workspace.is_idle, timeout=PROMPT_STOP_TIMEOUT_MS)
        assert workspace.status_word() == "Stopped"
        assert len(workspace.history.records()) == 1

    def test_nothing_is_fetched_with_the_tick_off(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """With "Show the pictures" off a run with an Images table saves nothing."""
        workspace.controller.analyse(sample_site.url(HOME_PATH))
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert "Images" in [dataset.name for dataset in workspace.results.datasets()]
        assert workspace.downloads.calls == []
        assert PICTURES_MESSAGE not in workspace.log_text()

    def test_nothing_is_fetched_after_a_refusal_or_without_images(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """A run refused by robots.txt, and one without an Images table, save nothing."""
        workspace.show_pictures(True)
        workspace.controller.analyse(sample_site.url(STAFF_PATH))
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.status_word() == STATUS_WORDS[RunStatus.BLOCKED]
        job = SiteJobs.links_only(sample_site.url(HOME_PATH))
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.controller.run()
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.status_word() == STATUS_WORDS[RunStatus.COMPLETED]
        assert workspace.downloads.calls == []

    def test_nothing_is_fetched_after_stop(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """A run with images that the user stopped saves nothing afterwards."""
        workspace.show_pictures(True)
        job = replace(
            SiteJobs.listing(sample_site, LONG_DELAY_SECONDS),
            extract_mode=ExtractMode.AUTO,
            auto_kinds=frozenset({DatasetKind.IMAGES}),
            item_selector="",
            fields=(),
        )
        workspace.setup.set_job(job)
        workspace.url_bar.set_url(job.start_url)
        workspace.controller.run()
        qtbot.waitUntil(workspace.has_results, timeout=RUN_TIMEOUT_MS)
        assert workspace.results.datasets()[0].name == "Images"
        workspace.controller.stop()
        qtbot.waitUntil(workspace.is_idle, timeout=PROMPT_STOP_TIMEOUT_MS)
        assert workspace.status_word() == STATUS_WORDS[RunStatus.CANCELLED]
        assert workspace.downloads.calls == []

    def test_more_pictures_than_the_limit_are_announced(
        self, prepared_workspace: Workspace, prepared_service: PreparedService, qtbot: QtBot
    ) -> None:
        """An Images table with more addresses than the limit says it fetches at most that many."""
        prepared_service.datasets = (MANY_IMAGES,)
        prepared_workspace.show_pictures(True)
        prepared_workspace.controller.analyse(GALLERY)
        qtbot.waitUntil(prepared_workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        line = PICTURES_LIMITED_MESSAGE.format(limit=MAX_AUTO_PICTURES, count=MANY_PICTURES)
        assert line in prepared_workspace.log_text()
        assert PICTURES_MESSAGE not in prepared_workspace.log_text()
        limits = prepared_workspace.downloads.limits_used
        assert limits == [(MAX_AUTO_PICTURES, MAX_AUTO_PICTURE_BYTES)]

    def test_save_files_after_the_pictures_keeps_the_full_limits(
        self, prepared_workspace: Workspace, prepared_service: PreparedService, qtbot: QtBot
    ) -> None:
        """"Save files" on the same table after the automatic fetch runs on the full service."""
        prepared_service.datasets = (MANY_IMAGES,)
        prepared_workspace.show_pictures(True)
        prepared_workspace.controller.analyse(GALLERY)
        qtbot.waitUntil(prepared_workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        prepared_workspace.dialogs.download_column = "src"
        prepared_workspace.click(SAVE_BUTTON)
        qtbot.waitUntil(prepared_workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert prepared_workspace.downloads.limits_used == [
            (MAX_AUTO_PICTURES, MAX_AUTO_PICTURE_BYTES),
            (MAX_DOWNLOAD_FILES, MAX_DOWNLOAD_BYTES),
        ]

    def test_nothing_is_fetched_once_the_window_has_closed(
        self, workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """A run whose end is handled after the window closed is recorded and fetches nothing.

        The run's thread ends, but its queued end has not been handled yet when the
        window closes; the event loop then handles it, as it does after ``closeEvent``.
        """
        workspace.show_pictures(True)
        workspace.downloads.hold = True
        workspace.controller.analyse(sample_site.url(HOME_PATH))
        assert workspace.runner.wait(RUN_TIMEOUT_MS)
        workspace.controller.shutdown()
        hits_at_close = len(sample_site.hits)
        qtbot.waitUntil(workspace.history_written, timeout=RUN_TIMEOUT_MS)
        QCoreApplication.processEvents()
        assert workspace.downloads.calls == []
        assert not workspace.download_runner.isRunning()
        assert len(sample_site.hits) == hits_at_close
        assert PICTURES_MESSAGE not in workspace.log_text()
        assert [record.status for record in workspace.history.records()] == [RunStatus.COMPLETED]

    def test_no_run_or_download_starts_once_the_window_has_closed(
        self, workspace: Workspace, sample_site: SampleSite
    ) -> None:
        """After ``shutdown`` neither Analyse, Run nor "Save files" starts anything."""
        workspace.results.show_datasets((IMAGES,))
        workspace.controller.shutdown()
        workspace.controller.analyse(sample_site.url(HOME_PATH))
        workspace.url_bar.set_url(sample_site.url(HOME_PATH))
        workspace.controller.run()
        workspace.controller.download_files()
        assert not workspace.runner.isRunning()
        assert not workspace.download_runner.isRunning()
        assert workspace.downloads.calls == []
        assert sample_site.hits == ()
        assert workspace.dialogs.column_questions == []

    def test_nothing_is_fetched_after_a_failure(
        self, failing_workspace: Workspace, sample_site: SampleSite, qtbot: QtBot
    ) -> None:
        """A run ended by an unexpected error saves nothing."""
        failing_workspace.show_pictures(True)
        failing_workspace.controller.analyse(sample_site.url(HOME_PATH))
        qtbot.waitUntil(failing_workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert failing_workspace.status_word() == STATUS_WORDS[RunStatus.FAILED]
        assert failing_workspace.downloads.calls == []


class TestPickOnThePage:
    """"Pick on the page": refusals, the waiting state, Stop, and how a pick ends."""

    def test_pick_fills_my_selectors_and_says_how_many_match(
        self, workspace: Workspace, qtbot: QtBot
    ) -> None:
        """A picked part lands in My selectors; the log counts the matching parts."""
        workspace.picks.part = PICKED
        workspace.url_bar.set_url(SHOP)
        workspace.click("pickButton")
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.picks.calls == [SHOP]
        job = workspace.setup.job(SHOP)
        assert job.extract_mode is ExtractMode.SELECTORS
        assert (job.item_selector, job.fields) == ("article.card", PICKED_FIELDS)
        assert workspace.log_text().splitlines()[-1].endswith(PICKED_LINE)
        assert workspace.status_word() == READY_TEXT
        message = workspace.preview.findChild(QWidget, "pickMessage")
        assert message is not None and not message.isVisibleTo(workspace.preview)

    def test_one_matching_part_is_said_in_the_singular(
        self, workspace: Workspace, qtbot: QtBot
    ) -> None:
        """A part that occurs once on the page is counted as one part."""
        workspace.picks.part = PICKED_ONE
        workspace.url_bar.set_url(SHOP)
        workspace.controller.pick()
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.log_text().splitlines()[-1].endswith(PICKED_ONE_LINE)

    def test_address_is_completed_and_shown(self, workspace: Workspace, qtbot: QtBot) -> None:
        """An address typed without a scheme is picked with https:// and shown so."""
        workspace.url_bar.set_url("example.com/shop.html")
        workspace.controller.pick()
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert workspace.picks.calls == [SHOP]
        assert workspace.url_bar.url() == SHOP

    def test_blank_address_starts_nothing(self, workspace: Workspace) -> None:
        """Without an address nothing starts, and the user is told as for Analyse."""
        workspace.controller.pick()
        assert NO_ADDRESS_MESSAGE in workspace.status.currentMessage()
        assert NO_ADDRESS_MESSAGE in workspace.log_text()
        assert workspace.picks.calls == []
        assert workspace.is_idle()

    def test_waiting_for_the_pick_shows_the_message_and_stop_ends_it(
        self, workspace: Workspace, qtbot: QtBot
    ) -> None:
        """While waiting: running state, Live preview with the message; Stop goes back to idle."""
        workspace.picks.hold = True
        workspace.picks.part = PICKED
        workspace.setup.set_job(OLD_SELECTORS)
        before = workspace.setup.job(SHOP)
        workspace.url_bar.set_url(SHOP)
        workspace.controller.pick()
        assert not workspace.is_idle()
        assert workspace._button("stopButton").isEnabled()
        assert not workspace._button("pickButton").isEnabled()
        assert workspace.shown_page() is workspace.preview
        message = workspace.preview.findChild(QWidget, "pickMessage")
        assert message is not None and message.isVisibleTo(workspace.preview)
        assert workspace.status_word() == PICKING_TEXT
        workspace.click("stopButton")
        assert PICK_STOP_MESSAGE in workspace.log_text()
        qtbot.waitUntil(workspace.is_idle, timeout=PROMPT_STOP_TIMEOUT_MS)
        assert not message.isVisibleTo(workspace.preview)
        assert workspace.status_word() == READY_TEXT
        assert workspace.setup.job(SHOP) == before
        assert "filled in" not in workspace.log_text()

    def test_nothing_starts_while_a_pick_waits(self, workspace: Workspace, qtbot: QtBot) -> None:
        """A run, a download and another pick are refused while the user picks."""
        workspace.picks.hold = True
        workspace.url_bar.set_url(SHOP)
        workspace.controller.pick()
        workspace.controller.run()
        workspace.controller.analyse(SHOP)
        workspace.results.show_datasets((IMAGES,))
        workspace.controller.download_files()
        workspace.controller.pick()
        log = workspace.log_text()
        assert log.count(PICK_IN_PROGRESS_MESSAGE) >= 2
        assert PICK_BUSY_MESSAGE in log
        assert workspace.picks.calls == [SHOP]
        assert workspace.downloads.calls == []
        assert workspace.history.records() == ()
        workspace.controller.stop()
        qtbot.waitUntil(workspace.is_idle, timeout=PROMPT_STOP_TIMEOUT_MS)

    def test_unexpected_error_is_shown_and_ends_the_pick(
        self, workspace: Workspace, qtbot: QtBot
    ) -> None:
        """A bug escaping the pick service is told in a message box; the panels go idle."""
        workspace.picks.failures_left = 1
        workspace.url_bar.set_url(SHOP)
        workspace.controller.pick()
        qtbot.waitUntil(workspace.is_idle, timeout=RUN_TIMEOUT_MS)
        assert [title for title, _ in workspace.dialogs.messages] == [UNEXPECTED_PICK_TITLE]
        assert "KeyError" in workspace.log_text()
        assert workspace.status_word() == READY_TEXT

    def test_closing_the_window_stops_the_pick(self, workspace: Workspace) -> None:
        """Closing while the user picks stops the pick and leaves no thread running."""
        workspace.picks.hold = True
        workspace.url_bar.set_url(SHOP)
        workspace.controller.pick()
        started = time.monotonic()
        assert workspace.window.close()
        assert not workspace.pick_runner.isRunning()
        assert time.monotonic() - started < PROMPT_STOP_SECONDS


class TestWorkFolder:
    """The work folder: named in the log's first line, opened by the header button."""

    def test_first_log_line_names_the_work_folder(self, workspace: Workspace) -> None:
        """The log starts with where pictures, files and exports are saved."""
        expected = WORK_FOLDER_MESSAGE.format(folder=workspace.work_folder)
        assert workspace.first_log_line().endswith(expected)

    def test_button_opens_the_work_folder(self, workspace: Workspace) -> None:
        """The header's Work folder button asks the dialogs to open the folder."""
        workspace.click("workFolderButton")
        assert workspace.dialogs.opened_folders == [workspace.work_folder]
