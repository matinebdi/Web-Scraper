from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from scrapelab.ui.panels.log_panel import LogPanel
from scrapelab.ui.panels.results_panel import ResultsPanel
from scrapelab.ui.panels.run_status_bar import RunStatusBar
from scrapelab.ui.panels.setup_panel import SetupPanel
from scrapelab.ui.panels.url_bar import UrlBar

WINDOW_TITLE: Final[str] = "Web Scraper"
APP_NAME: Final[str] = "Web Scraper"
LOGO_TEXT: Final[str] = "≡›"
NO_RECIPE_TEXT: Final[str] = "Unsaved recipe"
EDITED_TEXT: Final[str] = "{name} (edited)"
OPEN_RECIPE_TEXT: Final[str] = "Open recipe"
SAVE_RECIPE_TEXT: Final[str] = "Save recipe"
HISTORY_TEXT: Final[str] = "History"
WORK_FOLDER_TEXT: Final[str] = "Work folder"
WORK_FOLDER_TOOLTIP: Final[str] = (
    "Open the work folder: recipes, run history, exports, and the pictures and files saved"
)
THEME_TEXT: Final[str] = "☼"
THEME_TOOLTIP: Final[str] = "Switch between the light and the dark theme"
MAX_RECIPE_NAME_CHARS: Final[int] = 64
DEFAULT_WIDTH: Final[int] = 1_360
DEFAULT_HEIGHT: Final[int] = 900
MIN_WIDTH: Final[int] = 1_000
MIN_HEIGHT: Final[int] = 640
SETUP_WIDTH: Final[int] = 360
RESULTS_WIDTH: Final[int] = DEFAULT_WIDTH - SETUP_WIDTH
BODY_HEIGHT: Final[int] = 640
LOG_HEIGHT: Final[int] = 130
SPLITTER_HANDLE_WIDTH: Final[int] = 3
HEADER_MARGIN_X: Final[int] = 16
HEADER_MARGIN_Y: Final[int] = 8
HEADER_SPACING: Final[int] = 12
BUTTON_SPACING: Final[int] = 8


class MainWindow(QMainWindow):
    """Lays out the workspace: header, address bar, setup and results, log and status bar.

    From top to bottom: a header band with the name "Web Scraper", the open recipe's name
    and the Open recipe, Save recipe, History, Work folder and theme buttons; the address
    bar; the setup panel on the left beside the results panel on the right, in a splitter
    the user can drag; the activity log, in a second splitter below them; and the status bar. The
    window holds no behaviour of its own: each header button only emits its signal, and
    the controller decides what happens.

    Child object names: ``headerBar``, ``appLogo``, ``appTitle``, ``recipeName``,
    ``openRecipeButton``, ``saveRecipeButton``, ``historyButton``, ``workFolderButton``,
    ``themeButton``,
    ``workspaceSplitter`` (setup and results) and ``logSplitter`` (body and log).

    Attributes:
        open_recipe_requested: Emitted when the user presses Open recipe.
        save_recipe_requested: Emitted when the user presses Save recipe.
        history_requested: Emitted when the user presses History.
        work_folder_requested: Emitted when the user presses Work folder.
        theme_toggle_requested: Emitted when the user presses the theme button.
        closing: Emitted when the window is about to close, before it closes.
    """

    open_recipe_requested = Signal()
    save_recipe_requested = Signal()
    history_requested = Signal()
    work_folder_requested = Signal()
    theme_toggle_requested = Signal()
    closing = Signal()

    def __init__(
        self,
        url_bar: UrlBar,
        setup: SetupPanel,
        results: ResultsPanel,
        log: LogPanel,
        status: RunStatusBar,
        parent: QWidget | None = None,
    ) -> None:
        """Build the window around the given panels, with no recipe open.

        Args:
            url_bar: The address bar shown below the header; the window takes it over.
            setup: The setup panel shown on the left; the window takes it over.
            results: The results panel shown on the right; the window takes it over.
            log: The activity log shown below the panels; the window takes it over.
            status: The status bar at the bottom; the window takes it over.
            parent: Qt parent widget, or ``None`` for a top-level window.
        """
        super().__init__(parent)
        self.setObjectName("mainWindow")
        self.setWindowTitle(WINDOW_TITLE)
        self.setMinimumSize(MIN_WIDTH, MIN_HEIGHT)
        self.resize(DEFAULT_WIDTH, DEFAULT_HEIGHT)
        self._recipe_label: Final[QLabel] = QLabel(self)
        self._open_button: Final[QPushButton] = QPushButton(OPEN_RECIPE_TEXT, self)
        self._save_button: Final[QPushButton] = QPushButton(SAVE_RECIPE_TEXT, self)
        self._history_button: Final[QPushButton] = QPushButton(HISTORY_TEXT, self)
        self._work_folder_button: Final[QPushButton] = QPushButton(WORK_FOLDER_TEXT, self)
        self._theme_button: Final[QPushButton] = QPushButton(THEME_TEXT, self)
        self._build(url_bar, setup, results, log)
        self.setStatusBar(status)
        self._open_button.clicked.connect(self._request_open_recipe)
        self._save_button.clicked.connect(self._request_save_recipe)
        self._history_button.clicked.connect(self._request_history)
        self._work_folder_button.clicked.connect(self._request_work_folder)
        self._theme_button.clicked.connect(self._request_theme_toggle)
        self.set_recipe_name("")

    def set_recipe_name(self, name: str, edited: bool = False) -> None:
        """Show the open recipe's name in the header.

        Args:
            name: The recipe's name; empty means no recipe is open, which the header
                shows as "Unsaved recipe". Surrounding whitespace is removed.
            edited: Whether the settings now differ from the recipe's, shown as
                "<name> (edited)"; ignored when no recipe is open.

        Raises:
            ValueError: If the name is longer than ``MAX_RECIPE_NAME_CHARS`` characters.
        """
        trimmed = name.strip()
        if len(trimmed) > MAX_RECIPE_NAME_CHARS:
            raise ValueError(f"a recipe name has at most {MAX_RECIPE_NAME_CHARS} characters")
        shown = EDITED_TEXT.format(name=trimmed) if trimmed and edited else trimmed
        self._recipe_label.setText(shown or NO_RECIPE_TEXT)
        self._recipe_label.setToolTip(shown)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 - Qt virtual override
        """Announce that the window is closing, then let it close.

        ``closing`` is emitted first, so a receiver can stop the running scrape and wait
        for its thread while the panels still exist.

        Args:
            event: Qt's close event; it is accepted.
        """
        self.closing.emit()
        super().closeEvent(event)

    def _build(
        self, url_bar: UrlBar, setup: SetupPanel, results: ResultsPanel, log: LogPanel
    ) -> None:
        """Stack the header, the address bar and the two splitters in the central widget."""
        workspace = QSplitter(Qt.Orientation.Horizontal)
        workspace.setObjectName("workspaceSplitter")
        workspace.setHandleWidth(SPLITTER_HANDLE_WIDTH)
        workspace.setChildrenCollapsible(False)
        workspace.addWidget(setup)
        workspace.addWidget(results)
        workspace.setStretchFactor(1, 1)
        workspace.setSizes([SETUP_WIDTH, RESULTS_WIDTH])
        body = QSplitter(Qt.Orientation.Vertical)
        body.setObjectName("logSplitter")
        body.setHandleWidth(SPLITTER_HANDLE_WIDTH)
        body.setChildrenCollapsible(False)
        body.addWidget(workspace)
        body.addWidget(log)
        body.setStretchFactor(0, 1)
        body.setSizes([BODY_HEIGHT, LOG_HEIGHT])
        central = QWidget(self)
        column = QVBoxLayout(central)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self._build_header(central))
        column.addWidget(url_bar)
        column.addWidget(body, 1)
        self.setCentralWidget(central)

    def _build_header(self, central: QWidget) -> QWidget:
        """Build the header band: symbol, name and recipe on the left, buttons on the right."""
        header = QWidget(central)
        header.setObjectName("headerBar")
        header.setProperty("role", "bar")
        header.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        logo = QLabel(LOGO_TEXT, header)
        logo.setObjectName("appLogo")
        logo.setProperty("role", "logo")
        title = QLabel(APP_NAME, header)
        title.setObjectName("appTitle")
        title.setProperty("role", "app-title")
        self._recipe_label.setParent(header)
        self._recipe_label.setObjectName("recipeName")
        self._recipe_label.setProperty("role", "mono")
        row = QHBoxLayout(header)
        row.setContentsMargins(HEADER_MARGIN_X, HEADER_MARGIN_Y, HEADER_MARGIN_X, HEADER_MARGIN_Y)
        row.setSpacing(HEADER_SPACING)
        row.addWidget(logo)
        row.addWidget(title)
        row.addWidget(self._recipe_label)
        row.addStretch(1)
        buttons = QHBoxLayout()
        buttons.setSpacing(BUTTON_SPACING)
        named = (
            (self._open_button, "openRecipeButton"),
            (self._save_button, "saveRecipeButton"),
            (self._history_button, "historyButton"),
            (self._work_folder_button, "workFolderButton"),
            (self._theme_button, "themeButton"),
        )
        for button, name in named:
            button.setParent(header)
            button.setObjectName(name)
            buttons.addWidget(button)
        self._work_folder_button.setToolTip(WORK_FOLDER_TOOLTIP)
        self._theme_button.setProperty("role", "icon")
        self._theme_button.setToolTip(THEME_TOOLTIP)
        self._theme_button.setAccessibleName(THEME_TOOLTIP)
        row.addLayout(buttons)
        return header

    def _request_open_recipe(self) -> None:
        """Announce that the user pressed Open recipe."""
        self.open_recipe_requested.emit()

    def _request_save_recipe(self) -> None:
        """Announce that the user pressed Save recipe."""
        self.save_recipe_requested.emit()

    def _request_history(self) -> None:
        """Announce that the user pressed History."""
        self.history_requested.emit()

    def _request_work_folder(self) -> None:
        """Announce that the user pressed Work folder."""
        self.work_folder_requested.emit()

    def _request_theme_toggle(self) -> None:
        """Announce that the user pressed the theme button."""
        self.theme_toggle_requested.emit()
