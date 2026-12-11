import logging
import re
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, Qt, QThread

from scrapelab.core.crawl.dataset_merger import DatasetMerger
from scrapelab.core.downloads.download_service import DownloadService
from scrapelab.core.errors import DataLimitError, ExportError, RunInProgressError, StorageError
from scrapelab.core.exporters.export_service import ExportService
from scrapelab.core.limits import (
    DEFAULT_DELAY_SECONDS,
    MAX_AUTO_PICTURES,
    RUNNER_STOP_TIMEOUT_SECONDS,
)
from scrapelab.core.models import (
    Dataset,
    DatasetKind,
    DownloadResult,
    ExportFormat,
    ExtractMode,
    FetchedPage,
    FetchMode,
    LogEntry,
    LogLevel,
    PickedPart,
    PreviewFrame,
    Recipe,
    RobotsVerdict,
    RunRecord,
    RunStatus,
    ScrapeJob,
    ScrapeResult,
)
from scrapelab.core.storage.history_store import HistoryStore
from scrapelab.core.storage.recipe_store import RecipeStore
from scrapelab.ui.app.main_window import MainWindow
from scrapelab.ui.app.theme_manager import ThemeManager
from scrapelab.ui.dialogs.user_dialogs import FORMAT_NAMES, UserDialogs
from scrapelab.ui.panels.log_panel import LogPanel
from scrapelab.ui.panels.preview_panel import PreviewPanel
from scrapelab.ui.panels.results_panel import ResultsPanel
from scrapelab.ui.panels.run_status_bar import RunStatusBar
from scrapelab.ui.panels.setup_panel import SetupPanel
from scrapelab.ui.panels.url_bar import UrlBar
from scrapelab.ui.run.download_runner import DownloadRunner
from scrapelab.ui.run.pick_runner import PickRunner
from scrapelab.ui.run.run_signals import RunSignals
from scrapelab.ui.run.scrape_runner import ScrapeRunner

LOGGER: Final[logging.Logger] = logging.getLogger(__name__)
MILLISECONDS_PER_SECOND: Final[int] = 1_000
RUNNER_WAIT_MS: Final[int] = round(RUNNER_STOP_TIMEOUT_SECONDS * MILLISECONDS_PER_SECOND)
STATUS_MESSAGE_MS: Final[int] = 8_000
ANALYSE_PAGES: Final[int] = 1
ANALYSE_KINDS: Final[frozenset[DatasetKind]] = frozenset(
    kind for kind in DatasetKind if kind is not DatasetKind.RECORDS
)
SEPARATOR_TEXT: Final[str] = f"{'─' * 16}  New run  {'─' * 16}"
DOWNLOAD_SEPARATOR_TEXT: Final[str] = f"{'─' * 16}  Saving files  {'─' * 16}"
PICK_SEPARATOR_TEXT: Final[str] = f"{'─' * 16}  Picking  {'─' * 16}"
MAX_RECIPE_NAME_CHARS: Final[int] = 64
NOT_NAME_CHARACTERS: Final[re.Pattern[str]] = re.compile(r"\W+")
NAME_EDGE_CHARACTERS: Final[str] = "-_ "
DEFAULT_RECIPE_NAME: Final[str] = "my recipe"
NOT_STARTED_MESSAGE: Final[str] = "Nothing was started: {reason}"
RUN_IN_PROGRESS_MESSAGE: Final[str] = (
    "A run is still going. Press Stop, or wait for it to finish, before starting another."
)
STOP_MESSAGE: Final[str] = "Stopping: the run ends before its next page."
DOWNLOAD_IN_PROGRESS_MESSAGE: Final[str] = (
    "Files are being saved. Press Stop, or wait for it to finish, before starting a run."
)
DOWNLOAD_AGAIN_MESSAGE: Final[str] = (
    "Files are already being saved. Press Stop, or wait for it to finish, before saving more."
)
RUN_BEFORE_DOWNLOAD_MESSAGE: Final[str] = (
    "A run is still going. Press Stop, or wait for it to finish, before saving files."
)
NO_TABLE_MESSAGE: Final[str] = (
    "No table with rows is in view. Open the tab of a table, then press Save files."
)
NO_ADDRESS_COLUMN_MESSAGE: Final[str] = (
    "The table “{name}” has no column of web addresses, so there are no files to save."
)
DOWNLOAD_STARTED_MESSAGE: Final[str] = "Saving the files of the column “{column}” of “{name}”."
PICTURES_MESSAGE: Final[str] = "Fetching the pictures of the Images table."
PICTURES_LIMITED_MESSAGE: Final[str] = (
    "Fetching the pictures of the Images table: at most {limit} of its {count} addresses."
)
PICTURE_COLUMN: Final[str] = "src"
PICTURE_STATUSES: Final[frozenset[RunStatus]] = frozenset(
    {RunStatus.COMPLETED, RunStatus.PAGE_LIMIT}
)
CHROME_WORD: Final[str] = "chrome"
CHROME_REMEDY: Final[str] = (
    "To load pages without Chrome, choose “Fast, no browser” under “How to load pages” "
    "on the left; or install Google Chrome and try again."
)
# What Selenium and ChromeDriver say when the browser's session or window has gone,
# such as after the user closed the Chrome window; compared in lower case.
CHROME_GONE_WORDS: Final[tuple[str, ...]] = (
    "invalid session id",
    "no such window",
    "target window already closed",
    "disconnected",
    "not reachable",
)
CHROME_CLOSED_REMEDY: Final[str] = (
    "The Chrome window was closed before the page was read. Press Run again to start over."
)
DOWNLOAD_STOP_MESSAGE: Final[str] = "Stopping: saving ends before the next file."
PICK_BUSY_MESSAGE: Final[str] = (
    "Something is still going. Press Stop, or wait for it to finish, before picking."
)
PICK_IN_PROGRESS_MESSAGE: Final[str] = (
    "A pick is going. Click a part in the Chrome window, or press Stop, first."
)
PICK_STOP_MESSAGE: Final[str] = "Stopping: the Chrome window of the pick closes."
PICKED_MESSAGE: Final[str] = (
    "The selectors are filled in: {count} parts of the page match. Press Run to scrape them."
)
PICKED_ONE_MESSAGE: Final[str] = (
    "The selectors are filled in: 1 part of the page matches. Press Run to scrape it."
)
PICK_NOT_SHOWN_MESSAGE: Final[str] = "The picked part could not be filled in: {error}."
UNEXPECTED_PICK_LOG: Final[str] = "Picking stopped with an unexpected error: {error}"
UNEXPECTED_PICK_TITLE: Final[str] = "Picking stopped"
UNEXPECTED_PICK_TEXT: Final[str] = (
    "Picking a part of the page stopped because of an unexpected error in Web Scraper: "
    "{error}\n\nNothing was filled in. The details are in the activity log."
)
WORK_FOLDER_MESSAGE: Final[str] = (
    "Work folder: {folder}. Pictures and files are saved in its downloads folder, "
    "exports in its exports folder."
)
DOWNLOAD_NOT_SHOWN_MESSAGE: Final[str] = "The column of saved files could not be shown: {error}."
UNEXPECTED_DOWNLOAD_LOG: Final[str] = "Saving the files stopped with an unexpected error: {error}"
UNEXPECTED_DOWNLOAD_RESULT: Final[str] = "Saving the files stopped with an unexpected error."
UNEXPECTED_DOWNLOAD_TITLE: Final[str] = "Saving files stopped"
UNEXPECTED_DOWNLOAD_TEXT: Final[str] = (
    "Saving the files stopped because of an unexpected error in Web Scraper: {error}\n\n"
    "The table is shown as it was. Files saved until then stay in their folder inside "
    "{root}. The details are in the activity log."
)
UNEXPECTED_ERROR_LOG: Final[str] = "The run stopped with an unexpected error: {error}"
UNEXPECTED_ERROR_RESULT: Final[str] = "The run stopped with an unexpected error."
UNEXPECTED_ERROR_TITLE: Final[str] = "The run stopped"
UNEXPECTED_ERROR_TEXT: Final[str] = (
    "The run stopped because of an unexpected error in Web Scraper: {error}\n\n"
    "What was collected until then is still shown. The details are in the activity log."
)
HISTORY_FAILED_MESSAGE: Final[str] = "The run could not be added to the history: {error}."
NOTHING_TO_EXPORT_TITLE: Final[str] = "Nothing to export"
NOTHING_TO_EXPORT_TEXT: Final[str] = (
    "There are no results to export yet. Press Analyse or Run, then export the tables."
)
EXPORT_FAILED_TITLE: Final[str] = "Export not saved"
EXPORT_FAILED_TEXT: Final[str] = "Nothing was saved, because {error}."
EXPORT_OUTSIDE_TEXT: Final[str] = (
    "Nothing was saved, because the place you chose is outside the export folder. "
    "Exports are kept inside {root}; choose a file there or in one of its folders."
)
EXPORT_DONE_MESSAGE: Final[str] = "Exported as {kind} to {folder}: {names}."
OPEN_FAILED_TITLE: Final[str] = "Recipe not opened"
OPEN_FAILED_TEXT: Final[str] = "The recipe “{name}” cannot be shown: {error}."
OPENED_MESSAGE: Final[str] = "Opened the recipe “{name}”."
SAVE_FAILED_TITLE: Final[str] = "Recipe not saved"
BAD_NAME_TEXT: Final[str] = (
    "“{name}” cannot be used as a recipe name. Use 1 to 64 letters, digits, spaces, "
    "hyphens or underscores, starting and ending with a letter, digit or underscore."
)
STORAGE_FAILED_TEXT: Final[str] = "The recipe could not be saved: {error}."
SAVED_MESSAGE: Final[str] = "Saved the recipe “{name}” to {path}."
PICK_SHUTDOWN_TIMEOUT_MESSAGE: Final[str] = (
    "The pick did not stop within {seconds:.0f} seconds of closing the window."
)
SHUTDOWN_TIMEOUT_MESSAGE: Final[str] = (
    "The run did not stop within {seconds:.0f} seconds of closing the window."
)
DOWNLOAD_SHUTDOWN_TIMEOUT_MESSAGE: Final[str] = (
    "Saving the files did not stop within {seconds:.0f} seconds of closing the window."
)


class WorkspaceController(QObject):
    """Connects the window's requests to the runner, the stores and the exporters.

    It also passes the run's signals back to the panels. Every signal of ``RunSignals``
    is connected with ``Qt.ConnectionType.QueuedConnection``, so each handler runs on the
    window's thread although the run emits from its worker thread.

    Starting a run (Analyse or Run) hands the job to the runner first; only when the
    runner accepted it are the results, the preview, the robots chip and the status bar
    cleared, the status bar set to "Starting…", Run swapped for Stop, and Analyse, the
    Enter key and the export buttons disabled until the run ends. An address typed
    without a scheme is completed with ``https://`` and shown so in the address bar once
    the run has started. A blank address, one with a scheme other than http or https,
    settings that cannot make a job, and a start while a run is going start nothing, are
    not added to the history, and are told in the status bar and the activity log. A Run
    whose settings or address differ from the open recipe's shows the recipe's name as
    "<name> (edited)" in the header; saving or opening a recipe shows the plain name. The
    activity log is kept across runs: every run after the first begins with a separator
    line. "Enter another address" on the refusal puts the focus in the address field.

    While a run goes on, each picture is shown in the preview with its "Live" badge, which
    is taken away when the run ends in any way. Each scraped page fills the preview's
    HTML view and is merged, for display only, into the result tabs and the row count;
    if that merging reaches a declared limit, the tables keep what they show until the
    run ends. When it ends, the
    tabs show the run's own merged datasets. A run refused by robots.txt before anything
    was collected shows the refusal with the verdict that blocked it; one refused on a
    later page keeps its datasets on show, and the status bar says it was refused. Every
    ended run is added to the history; a history that cannot be written becomes a warning
    line in the log. An unexpected error ending the run is also shown in a message box.

    "Save files" downloads the files behind a column of addresses of the dataset in view
    (``download_files``). Whenever the dataset in view changes and nothing is running, the
    controller asks the download service which of its columns hold addresses and tells
    the results panel, which enables "Save files" only for such a dataset. While files are
    being saved the panels are in their running state, exactly as for a run, Stop stops
    the download, each progress report becomes "File n of m" instead of "Page n of m", and
    no run may start, as no download may start during a run. At its end the results show
    the dataset with its new ``file`` column, so every later export includes it; the
    status bar and one log line say how it ended. A download is not written to the
    history and leaves the header's recipe name alone. A run started afterwards rebuilds
    the results from its own data, without that column.

    What is in view follows the run: a run started in one of the two Chrome modes brings
    the Live preview into view, and a run that ends with data while the Live preview is
    in view brings its first table into view. A failed Chrome run whose message says the
    browser's session or window has gone (``CHROME_GONE_WORDS``) gets one more sentence
    in the status bar's note and one warning line in the log: the Chrome window was
    closed, and Run starts over. Otherwise a Chrome run that failed before its first
    page, with Chrome named in its message, gets instead: choose "Fast, no browser", or
    install Google Chrome. When a run ends as completed or at the page limit, "Show the
    pictures" is ticked and the run found an Images table with rows and a ``src``
    column, the controller saves that column's files by itself, through the same start
    as "Save files" (same running state, Stop, end and refusals) but on the smaller
    picture service (at most ``MAX_AUTO_PICTURES`` files and ``MAX_AUTO_PICTURE_BYTES``),
    after the run is in the history, and brings the Images tab into view when it ends,
    so its pictures are seen.

    A run that signs in first waits, after robots.txt allowed its address, until the user
    has signed in in the Chrome window: the Live preview comes into view with the sign-in
    message, the status bar says "Waiting for you to sign in", and Continue on the message
    lets the run go on (``ScrapeRunner.continue_after_sign_in``). Stop and closing the
    window end such a run as any other.

    "Pick on the page" (``pick``) opens the address bar's page in Chrome's own window and
    waits for the user to click the part they want, on the pick runner. While it waits
    the panels are in their running state, the Live preview shows the picking message,
    the status bar says "Waiting for you to pick a part of the page", Stop ends the pick,
    and no run or download may start. When the user clicked a part, the setup panel shows
    it in "My selectors" and one log line says how many parts of the page match; when
    nothing was picked, the pick's own log line has said why. The header's Work folder
    button opens the work folder in the file manager, and the log's first line names it.

    Closing the window hides it at once, then stops the run, the download and the pick
    and waits for their threads (see ``shutdown``), so a slow page or file never leaves a frozen
    window on the screen. From then on nothing starts: a run's end handled afterwards
    is still shown and added to the history, but fetches no pictures, and Analyse, Run
    and "Save files" start nothing.
    """

    def __init__(
        self,
        window: MainWindow,
        url_bar: UrlBar,
        setup: SetupPanel,
        results: ResultsPanel,
        preview: PreviewPanel,
        log: LogPanel,
        status: RunStatusBar,
        runner: ScrapeRunner,
        download_runner: DownloadRunner,
        pick_runner: PickRunner,
        signals: RunSignals,
        dialogs: UserDialogs,
        exports: ExportService,
        downloads: DownloadService,
        picture_downloads: DownloadService,
        recipes: RecipeStore,
        history: HistoryStore,
        theme: ThemeManager,
        work_folder: Path,
        parent: QObject | None = None,
    ) -> None:
        """Create the controller and connect it to the window, the panels and the run.

        Args:
            window: The main window, whose header buttons and closing are listened to.
            url_bar: The address bar: read for Run, given each robots verdict.
            setup: The setup panel: read for Run and Save recipe, filled by Open recipe.
            results: The results panel: shows the datasets or the refusal.
            preview: The live preview: shows each picture and each page's HTML.
            log: The activity log.
            status: The status bar.
            runner: Runs each job on its worker thread.
            download_runner: Saves the files of a dataset on its worker thread.
            pick_runner: Runs each pick on its worker thread.
            signals: The signals every runner's observer emits on.
            dialogs: Asks the user every question and shows every message box.
            exports: Writes the shown datasets to files inside the export folder.
            downloads: Says which columns of a dataset hold addresses of files to save,
                and saves them when the user presses "Save files".
            picture_downloads: Saves the pictures fetched by themselves after a run;
                the same service with smaller limits
                (``downloads.limited(MAX_AUTO_PICTURES, MAX_AUTO_PICTURE_BYTES)``).
            recipes: Saves recipes.
            history: Records every ended run.
            theme: Switches the application between light and dark.
            work_folder: The folder holding recipes, history, exports and downloads;
                named in the log's first line and opened by the Work folder button.
            parent: Qt parent object, usually the window, or ``None``.
        """
        super().__init__(parent)
        self._window: Final[MainWindow] = window
        self._url_bar: Final[UrlBar] = url_bar
        self._setup: Final[SetupPanel] = setup
        self._results: Final[ResultsPanel] = results
        self._preview: Final[PreviewPanel] = preview
        self._log_panel: Final[LogPanel] = log
        self._status: Final[RunStatusBar] = status
        self._runner: Final[ScrapeRunner] = runner
        self._download_runner: Final[DownloadRunner] = download_runner
        self._pick_runner: Final[PickRunner] = pick_runner
        self._dialogs: Final[UserDialogs] = dialogs
        self._exports: Final[ExportService] = exports
        self._downloads: Final[DownloadService] = downloads
        self._picture_downloads: Final[DownloadService] = picture_downloads
        self._recipes: Final[RecipeStore] = recipes
        self._history: Final[HistoryStore] = history
        self._theme: Final[ThemeManager] = theme
        self._work_folder: Final[Path] = work_folder
        self._job: ScrapeJob | None = None
        self._started_at: datetime = self._now()
        self._merger: DatasetMerger = DatasetMerger()
        self._display_full: bool = False
        self._pages_seen: int = 0
        self._blocking_verdict: RobotsVerdict | None = None
        self._download: Dataset | None = None
        self._pictures_name: str = ""
        self._busy: bool = False
        self._picking: bool = False
        self._closing: bool = False
        self._starts: int = 0
        self._recipe: Recipe | None = None
        self._connect_requests()
        self._connect_run(signals)
        self._log(LogLevel.INFO, WORK_FOLDER_MESSAGE.format(folder=work_folder))

    def analyse(self, url: str) -> None:
        """Run a one-page job that auto-detects every kind of content.

        Pages are loaded the way the setup panel says (``SetupPanel.fetch_mode()``), after
        the user has signed in when "Sign in first" is ticked (``SetupPanel.signs_in_first()``).
        An address without a scheme is completed with ``https://``; when it came from the
        address bar, the bar shows the completed address once the run has started.

        Args:
            url: The page's address; surrounding whitespace is removed. A blank address or
                one with a scheme other than http or https starts nothing and is told to
                the user.
        """
        try:
            address = self._url_bar.completed(url)
        except ValueError as error:
            self._refuse_start(str(error))
            return
        typed = url.strip()
        job = ScrapeJob(
            start_url=address,
            fetch_mode=self._setup.fetch_mode(),
            extract_mode=ExtractMode.AUTO,
            auto_kinds=ANALYSE_KINDS,
            item_selector="",
            fields=(),
            next_page="",
            max_pages=ANALYSE_PAGES,
            delay_seconds=DEFAULT_DELAY_SECONDS,
            sign_in_first=self._setup.signs_in_first(),
        )
        if self._start(job) and self._url_bar.url() == typed:
            self._url_bar.set_url(address)

    def run(self) -> None:
        """Run the job the setup panel describes, starting at the address bar's address.

        An address without a scheme is completed with ``https://`` and shown so once the
        run has started. A blank address, another scheme, and settings that cannot make a
        job start nothing; the reason is told to the user. When a recipe is open, the
        header says whether this run's job differs from the recipe's.
        """
        try:
            address = self._url_bar.completed(self._url_bar.url())
            job = self._setup.job(address)
        except ValueError as error:
            self._refuse_start(str(error))
            return
        if not self._start(job):
            return
        self._url_bar.set_url(address)
        if self._recipe is not None:
            self._window.set_recipe_name(self._recipe.name, edited=job != self._recipe.job)

    def pick(self) -> None:
        """Open the address bar's page in Chrome's window and let the user pick a part of it.

        The address is completed with ``https://`` when it names no scheme, and shown so
        once the pick has started. A blank address, another scheme, and a start while a
        run, a download or another pick is going start nothing; the reason is told to the
        user. Once the window has closed nothing starts and nothing is told.
        """
        if self._closing:
            return
        try:
            address = self._url_bar.completed(self._url_bar.url())
        except ValueError as error:
            self._refuse_start(str(error))
            return
        if self._busy or self._picking:
            self._refuse_start(PICK_BUSY_MESSAGE)
            return
        try:
            self._pick_runner.start_pick(address)
        except (RuntimeError, ValueError):
            self._refuse_start(PICK_BUSY_MESSAGE)
            return
        self._picking = True
        self._url_bar.set_url(address)
        self._url_bar.clear_verdict()
        self._status.clearMessage()
        self._status.show_picking()
        self._set_running(True)
        self._results.show_preview()
        self._preview.show_picking(address)
        if self._starts > 0:
            self._log(LogLevel.INFO, PICK_SEPARATOR_TEXT)
        self._starts += 1

    def open_work_folder(self) -> None:
        """Open the work folder in the system's file manager."""
        self._dialogs.open_folder(self._work_folder)

    def stop(self) -> None:
        """Ask the current run, download or pick to stop.

        A run ends before its next page, a download before its next file, a pick at once.
        The user is told in the status bar and the log. Nothing happens when none is going.
        """
        if self._picking:
            self._pick_runner.stop()
            self._status.showMessage(PICK_STOP_MESSAGE, STATUS_MESSAGE_MS)
            self._log(LogLevel.INFO, PICK_STOP_MESSAGE)
            return
        if self._download is not None:
            self._download_runner.stop()
            self._status.showMessage(DOWNLOAD_STOP_MESSAGE, STATUS_MESSAGE_MS)
            self._log(LogLevel.INFO, DOWNLOAD_STOP_MESSAGE)
            return
        if self._job is None:
            return
        self._runner.stop()
        self._status.showMessage(STOP_MESSAGE, STATUS_MESSAGE_MS)
        self._log(LogLevel.INFO, STOP_MESSAGE)

    def download_files(self) -> None:
        """Save the files behind a column of addresses of the dataset in view.

        With one address column the download starts at once; with several, the user is
        asked which one, and a cancelled question starts nothing. No dataset with rows in
        view, a dataset without an address column, and a start while a run or another
        download is going start nothing and are told in the status bar and the log. While
        the files are being saved the panels are in their running state and Stop stops
        it; at the end the results show the dataset with its new ``file`` column. Once
        the window has closed (``shutdown``) nothing is asked and nothing starts.
        """
        if self._closing:
            return
        if self._picking:
            self._refuse_start(PICK_IN_PROGRESS_MESSAGE)
            return
        if self._job is not None:
            self._refuse_start(RUN_BEFORE_DOWNLOAD_MESSAGE)
            return
        if self._download is not None:
            self._refuse_start(DOWNLOAD_AGAIN_MESSAGE)
            return
        dataset = self._results.current_dataset()
        if dataset is None or not dataset.rows:
            self._refuse_start(NO_TABLE_MESSAGE)
            return
        columns = self._downloads.address_columns(dataset)
        if not columns:
            self._refuse_start(NO_ADDRESS_COLUMN_MESSAGE.format(name=dataset.name))
            return
        column = columns[0] if len(columns) == 1 else self._dialogs.choose_download_column(columns)
        if column is None:
            return
        started = DOWNLOAD_STARTED_MESSAGE.format(column=column, name=dataset.name)
        self._start_download(dataset, column, self._downloads, (started,))

    def _start_download(
        self, dataset: Dataset, column: str, service: DownloadService, lines: tuple[str, ...]
    ) -> bool:
        """Hand a dataset's column to the download runner and put the panels in their running state.

        This is the one way a download starts: from "Save files", on the full service,
        and for the pictures after a run, on the picture service. The log gets the
        separator, when it is not the first line, then ``lines``. Once the window has
        closed nothing starts and nothing is told.

        Returns:
            Whether the runner accepted the download; a refusal has been told to the user.
        """
        if self._closing:
            return False
        try:
            self._download_runner.start_download(dataset, column, service)
        except RuntimeError:
            self._refuse_start(DOWNLOAD_AGAIN_MESSAGE)
            return False
        self._download = dataset
        self._status.clearMessage()
        self._status.show_saving()
        self._set_running(True)
        if self._starts > 0:
            self._log(LogLevel.INFO, DOWNLOAD_SEPARATOR_TEXT)
        self._starts += 1
        for line in lines:
            self._log(LogLevel.INFO, line)
        return True

    def export(self, export_format: ExportFormat) -> None:
        """Ask where to save, then export the datasets the results panel shows.

        With nothing shown, or when the export fails, the user is told why in a message
        box; a cancelled question does nothing. The files written are named in the log.

        Args:
            export_format: The format of the export button the user pressed.
        """
        datasets = self._results.datasets()
        if not datasets:
            self._dialogs.show_message(NOTHING_TO_EXPORT_TITLE, NOTHING_TO_EXPORT_TEXT)
            return
        target = self._dialogs.ask_export_path(export_format, self._exports.root)
        if target is None:
            return
        try:
            files = self._exports.export(datasets, export_format, target)
        except ExportError as error:
            self._dialogs.show_message(EXPORT_FAILED_TITLE, self._export_failure(target, error))
            return
        self._log_export(export_format, files)

    def open_recipe(self) -> None:
        """Show the recipe dialog and load the chosen recipe into the panels.

        The recipe's settings fill the setup panel, its address the address bar, and its
        name appears in the header. A cancelled dialog changes nothing.
        """
        recipe = self._dialogs.choose_recipe()
        if recipe is None:
            return
        try:
            self._setup.set_job(recipe.job)
            self._url_bar.set_url(recipe.job.start_url)
        except ValueError as error:
            text = OPEN_FAILED_TEXT.format(name=recipe.name, error=error)
            self._dialogs.show_message(OPEN_FAILED_TITLE, text)
            return
        self._set_recipe(recipe)
        self._log(LogLevel.INFO, OPENED_MESSAGE.format(name=recipe.name))

    def save_recipe(self) -> None:
        """Ask for a name and save the current settings and address as a recipe.

        The address is completed with ``https://`` when it names no scheme, as for a run.
        Settings that cannot make a job, a name that is not file-safe and a store that
        cannot write are each told in a message box; a cancelled question does nothing.
        """
        try:
            job = self._setup.job(self._url_bar.completed(self._url_bar.url()))
        except ValueError as error:
            self._dialogs.show_message(SAVE_FAILED_TITLE, str(error))
            return
        suggestion = self._recipe.name if self._recipe is not None else ""
        suggestion = suggestion or self._suggested_recipe_name(job.start_url)
        name = self._dialogs.ask_recipe_name(suggestion)
        if name is None:
            return
        try:
            recipe = Recipe(name, job)
        except ValueError:
            self._dialogs.show_message(SAVE_FAILED_TITLE, BAD_NAME_TEXT.format(name=name))
            return
        try:
            path = self._recipes.save(recipe)
        except StorageError as error:
            self._dialogs.show_message(SAVE_FAILED_TITLE, STORAGE_FAILED_TEXT.format(error=error))
            return
        self._url_bar.set_url(job.start_url)
        self._set_recipe(recipe)
        self._log(LogLevel.INFO, SAVED_MESSAGE.format(name=recipe.name, path=path))

    def show_history(self) -> None:
        """Show the history dialog."""
        self._dialogs.show_history()

    def toggle_theme(self) -> None:
        """Switch the application between the light and the dark theme."""
        self._theme.toggle()

    def shutdown(self) -> None:
        """Hide the window, then stop the run, the download and the pick, and wait for them.

        The window disappears at once, so the wait never shows as a frozen window. Each
        thread is waited for at most ``RUNNER_STOP_TIMEOUT_SECONDS``; neither is ever
        terminated. A thread still running after its wait is logged. From this call on
        the controller is closing: no run, download or pick starts any more, whether asked
        by a button or by a run's end handled afterwards, which is still shown and added
        to the history. Calling it again changes nothing more.
        """
        self._closing = True
        self._window.hide()
        self._runner.stop()
        self._download_runner.stop()
        self._pick_runner.stop()
        self._wait_for(self._runner, SHUTDOWN_TIMEOUT_MESSAGE)
        self._wait_for(self._download_runner, DOWNLOAD_SHUTDOWN_TIMEOUT_MESSAGE)
        self._wait_for(self._pick_runner, PICK_SHUTDOWN_TIMEOUT_MESSAGE)

    def _wait_for(self, thread: QThread, timeout_message: str) -> None:
        """Wait for a runner's thread to end, logging ``timeout_message`` when it does not."""
        if thread.wait(RUNNER_WAIT_MS):
            return
        message = timeout_message.format(seconds=RUNNER_STOP_TIMEOUT_SECONDS)
        LOGGER.warning(message)
        self._log(LogLevel.WARNING, message)

    def _connect_requests(self) -> None:
        """Connect the buttons of the panels and the window to the public methods."""
        self._url_bar.analyse_requested.connect(self.analyse)
        self._setup.run_requested.connect(self.run)
        self._setup.stop_requested.connect(self.stop)
        self._setup.pick_requested.connect(self.pick)
        self._results.export_requested.connect(self.export)
        self._results.download_requested.connect(self.download_files)
        self._results.current_dataset_changed.connect(self._show_download_columns)
        self._results.new_address_requested.connect(self._url_bar.focus_address)
        self._window.open_recipe_requested.connect(self.open_recipe)
        self._window.save_recipe_requested.connect(self.save_recipe)
        self._window.history_requested.connect(self.show_history)
        self._window.work_folder_requested.connect(self.open_work_folder)
        self._window.theme_toggle_requested.connect(self.toggle_theme)
        self._window.closing.connect(self.shutdown)
        self._preview.continue_requested.connect(self._runner.continue_after_sign_in)

    def _connect_run(self, signals: RunSignals) -> None:
        """Connect every run signal to its handler, queued onto the window's thread."""
        queued = Qt.ConnectionType.QueuedConnection
        signals.log_added.connect(self._on_log, queued)
        signals.progress_changed.connect(self._on_progress, queued)
        signals.robots_checked.connect(self._on_robots, queued)
        signals.frame_captured.connect(self._on_frame, queued)
        signals.page_scraped.connect(self._on_page, queued)
        signals.run_completed.connect(self._on_completed, queued)
        signals.run_failed.connect(self._on_failed, queued)
        signals.download_completed.connect(self._on_download_completed, queued)
        signals.sign_in_requested.connect(self._on_sign_in, queued)
        signals.pick_completed.connect(self._on_pick_completed, queued)

    def _start(self, job: ScrapeJob) -> bool:
        """Hand a job to the runner, then reset the panels for the new run.

        The panels are reset after the runner accepted the job, so a refused start leaves
        the current run's display alone. The run's signals are queued, so none of them
        is handled before this method returns. Once the window has closed nothing starts
        and nothing is told.

        Returns:
            Whether the runner accepted the job; a refusal has been told to the user.
        """
        if self._closing:
            return False
        if self._picking:
            self._refuse_start(PICK_IN_PROGRESS_MESSAGE)
            return False
        if self._download is not None:
            self._refuse_start(DOWNLOAD_IN_PROGRESS_MESSAGE)
            return False
        try:
            self._runner.start_job(job)
        except RunInProgressError:
            self._refuse_start(RUN_IN_PROGRESS_MESSAGE)
            return False
        self._job = job
        self._started_at = self._now()
        self._merger = DatasetMerger()
        self._display_full = False
        self._pages_seen = 0
        self._blocking_verdict = None
        self._results.clear()
        self._preview.clear()
        if job.fetch_mode is not FetchMode.HTTP:
            self._results.show_preview()
        self._url_bar.clear_verdict()
        self._status.clearMessage()
        self._status.show_starting()
        self._set_running(True)
        if self._starts > 0:
            self._log(LogLevel.INFO, SEPARATOR_TEXT)
        self._starts += 1
        return True

    def _set_running(self, running: bool) -> None:
        """Switch the setup panel, the address bar and the export buttons together.

        Back to idle, the results panel is told again which columns of the dataset in
        view hold addresses, since that is not worked out while something runs.
        """
        self._busy = running
        self._setup.set_running(running)
        self._url_bar.set_running(running)
        self._results.set_running(running)
        if not running:
            self._show_download_columns()

    def _show_download_columns(self) -> None:
        """Tell the results panel which columns of the dataset in view hold addresses.

        Nothing is asked while a run or a download is going: "Save files" is off then,
        and the columns are worked out once it has ended.
        """
        dataset = self._results.current_dataset()
        if self._busy or dataset is None:
            return
        self._results.set_download_columns(self._downloads.address_columns(dataset))

    def _refuse_start(self, reason: str) -> None:
        """Tell the user, in the status bar and the log, why nothing was started."""
        message = NOT_STARTED_MESSAGE.format(reason=reason)
        self._status.showMessage(message, STATUS_MESSAGE_MS)
        self._log(LogLevel.WARNING, message)

    def _on_log(self, entry: LogEntry) -> None:
        """Add a line the run reported to the activity log."""
        self._log_panel.append(entry)

    def _on_progress(self, number: int, count: int) -> None:
        """Show the page the run is working on, or the file the download is saving."""
        if self._download is not None:
            self._status.show_file_progress(number, count)
            return
        self._status.show_progress(number, count)

    def _on_robots(self, verdict: RobotsVerdict) -> None:
        """Show a robots.txt verdict on the chip and remember a refusal for the run's end."""
        self._url_bar.show_verdict(verdict)
        if not verdict.allowed:
            self._blocking_verdict = verdict

    def _on_sign_in(self, url: str) -> None:
        """Ask the user to sign in: the message in the Live preview, brought into view.

        The status bar says "Waiting for you to sign in"; the run's own log line says the
        same in the activity log. Continue on the message lets the run go on.
        """
        self._preview.show_sign_in(url)
        self._results.show_preview()
        self._status.show_waiting_for_sign_in()

    def _on_frame(self, frame: PreviewFrame) -> None:
        """Show a new picture of the hidden browser."""
        self._preview.show_frame(frame)

    def _on_page(self, page: FetchedPage, datasets: tuple[Dataset, ...]) -> None:
        """Show a scraped page's HTML and add its datasets to the tables shown so far.

        Once the display's merging reaches a declared limit, the tables keep what they
        show; the run's own result replaces them when it ends.
        """
        self._pages_seen += 1
        self._preview.show_page(page)
        if self._display_full:
            return
        try:
            self._merger.add(datasets)
        except DataLimitError:
            self._display_full = True
            return
        self._results.show_datasets(self._merger.merged())
        self._status.show_rows(self._merger.row_count)

    def _on_completed(self, result: ScrapeResult) -> None:
        """Show how the run ended, end the live preview, re-enable Run and record the run.

        When the Live preview is in view and the run has data, the first table comes
        into view. A failed Chrome run names its remedy (``_chrome_remedy``) in the status
        bar and the log. After a good run the pictures of its Images table are fetched
        (``_fetch_pictures``), once the run is in the history, unless the window has
        closed meanwhile. A result for a job other than the current one (a run that
        ended while the next was already starting) is ignored.
        """
        if result.job is not self._job:
            return
        self._job = None
        self._preview.end_run()
        self._status.clearMessage()
        remedy = self._chrome_remedy(result)
        if remedy:
            self._status.show_result(replace(result, message=f"{result.message} {remedy}"))
        else:
            self._status.show_result(result)
        verdict = self._blocking_verdict
        blocked = result.status is RunStatus.BLOCKED and not result.datasets
        if blocked and verdict is not None:
            self._results.show_refusal(verdict)
        else:
            self._results.show_datasets(result.datasets)
            if result.datasets and self._results.current_dataset() is None:
                self._results.select_dataset(result.datasets[0].name)
        self._set_running(False)
        if remedy:
            self._log(LogLevel.WARNING, remedy)
        self._record(result)
        self._fetch_pictures(result)

    @staticmethod
    def _chrome_remedy(result: ScrapeResult) -> str:
        """The sentence that tells the user what to do after a failed Chrome run, or "".

        A failure saying the browser's session or window has gone (``CHROME_GONE_WORDS``)
        means the Chrome window was closed: Run starts over. A failure before any page
        that names Chrome means Chrome could not be started: choose "Fast, no browser"
        or install it. Any other run gets no sentence.
        """
        if result.status is not RunStatus.FAILED or result.job.fetch_mode is FetchMode.HTTP:
            return ""
        message = result.message.casefold()
        if any(words in message for words in CHROME_GONE_WORDS):
            return CHROME_CLOSED_REMEDY
        if result.pages_scraped == 0 and CHROME_WORD in message:
            return CHROME_REMEDY
        return ""

    def _fetch_pictures(self, result: ScrapeResult) -> None:
        """Start saving the pictures of a good run's Images table, as "Save files" would.

        Nothing happens once the window has closed, nor unless the run ended as completed
        or at the page limit, "Show the pictures" is ticked, and the result has an Images
        table with rows and a ``src`` column. The pictures are saved by the picture
        service, with its smaller limits; when the column holds more different addresses
        than ``MAX_AUTO_PICTURES``, the log line says so. The Images tab comes into view
        when the download ends.
        """
        if self._closing or result.status not in PICTURE_STATUSES:
            return
        if not self._setup.shows_pictures():
            return
        images = next(
            (
                dataset
                for dataset in result.datasets
                if dataset.kind is DatasetKind.IMAGES
                and dataset.rows
                and PICTURE_COLUMN in dataset.columns
            ),
            None,
        )
        if images is None:
            return
        started = DOWNLOAD_STARTED_MESSAGE.format(column=PICTURE_COLUMN, name=images.name)
        lines = (self._pictures_line(images), started)
        if self._start_download(images, PICTURE_COLUMN, self._picture_downloads, lines):
            self._pictures_name = images.name

    @staticmethod
    def _pictures_line(images: Dataset) -> str:
        """The log line announcing the pictures, naming the limit when the table has more.

        The different non-blank cells of the ``src`` column are counted, as an estimate
        of the addresses the download will find.
        """
        position = images.columns.index(PICTURE_COLUMN)
        addresses = {row[position].strip() for row in images.rows} - {""}
        if len(addresses) <= MAX_AUTO_PICTURES:
            return PICTURES_MESSAGE
        return PICTURES_LIMITED_MESSAGE.format(limit=MAX_AUTO_PICTURES, count=len(addresses))

    def _on_download_completed(self, result: DownloadResult) -> None:
        """Show how saving the files ended and the dataset with its new column, then go idle.

        When the pictures of a run's Images table were fetched, that tab comes into view.
        A result arriving when no download is going is ignored.
        """
        if self._download is None:
            return
        self._download = None
        pictures_name = self._pictures_name
        self._pictures_name = ""
        self._status.clearMessage()
        self._status.show_download_result(result)
        try:
            self._results.replace_dataset(result.dataset)
            if pictures_name:
                self._results.select_dataset(pictures_name)
        except ValueError as error:
            self._log(LogLevel.WARNING, DOWNLOAD_NOT_SHOWN_MESSAGE.format(error=error))
        self._set_running(False)
        level = LogLevel.INFO if result.saved > 0 or result.cancelled else LogLevel.WARNING
        self._log(level, result.message)

    def _on_download_failed(self, error: str) -> None:
        """Report a download ended by an unexpected error and return the panels to idle."""
        self._download = None
        self._pictures_name = ""
        self._log(LogLevel.ERROR, UNEXPECTED_DOWNLOAD_LOG.format(error=error))
        self._status.clearMessage()
        self._status.show_download_failed(UNEXPECTED_DOWNLOAD_RESULT)
        self._set_running(False)
        text = UNEXPECTED_DOWNLOAD_TEXT.format(error=error, root=self._downloads.root)
        self._dialogs.show_message(UNEXPECTED_DOWNLOAD_TITLE, text)

    def _on_pick_completed(self, part: PickedPart | None) -> None:
        """End the pick: back to idle, and fill in "My selectors" when a part was picked.

        With ``None`` nothing more is told: the pick's own last log line said why nothing
        was picked. A result arriving when no pick is going is ignored.
        """
        if not self._picking:
            return
        self._picking = False
        self._preview.end_run()
        self._status.clearMessage()
        self._status.show_idle()
        self._set_running(False)
        if part is None:
            return
        try:
            self._setup.set_picked(part)
        except ValueError as error:
            self._log(LogLevel.WARNING, PICK_NOT_SHOWN_MESSAGE.format(error=error))
            return
        count = part.match_count
        message = PICKED_ONE_MESSAGE if count == 1 else PICKED_MESSAGE.format(count=count)
        self._log(LogLevel.INFO, message)

    def _on_pick_failed(self, error: str) -> None:
        """Report a pick ended by an unexpected error and return the panels to idle."""
        self._picking = False
        self._preview.end_run()
        self._log(LogLevel.ERROR, UNEXPECTED_PICK_LOG.format(error=error))
        self._status.clearMessage()
        self._status.show_idle()
        self._set_running(False)
        self._dialogs.show_message(UNEXPECTED_PICK_TITLE, UNEXPECTED_PICK_TEXT.format(error=error))

    def _on_failed(self, error: str) -> None:
        """Report a run, a download or a pick ended by an unexpected error; re-enable Run.

        A failed run also ends the live preview.
        """
        if self._picking:
            self._on_pick_failed(error)
            return
        if self._download is not None:
            self._on_download_failed(error)
            return
        job = self._job
        self._job = None
        self._preview.end_run()
        self._log(LogLevel.ERROR, UNEXPECTED_ERROR_LOG.format(error=error))
        self._status.clearMessage()
        if job is not None:
            self._status.show_result(self._failed_result(job))
        self._set_running(False)
        text = UNEXPECTED_ERROR_TEXT.format(error=error)
        self._dialogs.show_message(UNEXPECTED_ERROR_TITLE, text)

    def _failed_result(self, job: ScrapeJob) -> ScrapeResult:
        """The result the status bar shows for a run ended by an unexpected error."""
        finished_at = self._now()
        return ScrapeResult(
            job=job,
            status=RunStatus.FAILED,
            datasets=self._merger.merged(),
            pages_scraped=min(self._pages_seen, job.max_pages),
            message=UNEXPECTED_ERROR_RESULT,
            started_at=self._started_at,
            finished_at=max(finished_at, self._started_at),
        )

    def _record(self, result: ScrapeResult) -> None:
        """Add an ended run to the history, logging a warning when it cannot be written."""
        duration = (result.finished_at - result.started_at).total_seconds()
        record = RunRecord(
            started_at=result.started_at,
            start_url=result.job.start_url,
            status=result.status,
            pages_scraped=result.pages_scraped,
            row_count=sum(len(dataset.rows) for dataset in result.datasets),
            duration_seconds=duration,
        )
        try:
            self._history.add(record)
        except StorageError as error:
            self._log(LogLevel.WARNING, HISTORY_FAILED_MESSAGE.format(error=error))

    def _export_failure(self, target: Path, error: ExportError) -> str:
        """Say in plain words why an export was not saved."""
        if self._inside_export_folder(target):
            return EXPORT_FAILED_TEXT.format(error=error)
        return EXPORT_OUTSIDE_TEXT.format(root=self._exports.root)

    def _inside_export_folder(self, target: Path) -> bool:
        """Whether a target names a path strictly inside the export folder."""
        root = self._exports.root
        try:
            resolved = (root / target).resolve()
        except (OSError, RuntimeError, ValueError):
            return False
        return resolved != root and resolved.is_relative_to(root)

    def _log_export(self, export_format: ExportFormat, files: tuple[Path, ...]) -> None:
        """Name the files an export wrote in the activity log."""
        assert files, "an exporter writes at least one file"
        names = ", ".join(path.name for path in files)
        kind = FORMAT_NAMES[export_format]
        message = EXPORT_DONE_MESSAGE.format(kind=kind, folder=files[0].parent, names=names)
        self._log(LogLevel.INFO, message)

    def _set_recipe(self, recipe: Recipe) -> None:
        """Remember the open recipe and show its plain name in the header."""
        self._recipe = recipe
        self._window.set_recipe_name(recipe.name)

    @staticmethod
    def _suggested_recipe_name(url: str) -> str:
        """A file-safe recipe name made from an address's host, such as ``books-toscrape-com``."""
        try:
            host = urlsplit(url).hostname or ""
        except ValueError:
            host = ""
        cleaned = NOT_NAME_CHARACTERS.sub("-", host).strip(NAME_EDGE_CHARACTERS)
        shortened = cleaned[:MAX_RECIPE_NAME_CHARS].rstrip(NAME_EDGE_CHARACTERS)
        return shortened or DEFAULT_RECIPE_NAME

    def _log(self, level: LogLevel, message: str) -> None:
        """Add a line of the controller's own to the activity log."""
        self._log_panel.append(LogEntry(self._now(), level, message))

    @staticmethod
    def _now() -> datetime:
        """The current local time, with its time zone."""
        return datetime.now().astimezone()
