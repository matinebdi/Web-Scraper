from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from typing import Final

import pytest
from PySide6.QtCore import Qt, SignalInstance
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QPushButton, QSplitter
from pytestqt.qtbot import QtBot

from scrapelab.core.models import DatasetKind, ExtractMode, FetchMode, RunStatus, ScrapeJob, ScrapeResult
from scrapelab.ui.app.main_window import MIN_HEIGHT, MIN_WIDTH, NO_RECIPE_TEXT, MainWindow
from scrapelab.ui.panels.log_panel import LogPanel
from scrapelab.ui.panels.preview_panel import PreviewPanel
from scrapelab.ui.panels.results_panel import ResultsPanel
from scrapelab.ui.panels.run_status_bar import RunStatusBar
from scrapelab.ui.panels.selector_fields_editor import SelectorFieldsEditor
from scrapelab.ui.panels.setup_panel import SetupPanel
from scrapelab.ui.panels.thumbnail_cache import ThumbnailCache
from scrapelab.ui.panels.url_bar import UrlBar

SIGNAL_TIMEOUT_MS: Final[int] = 1_000
TOO_LONG_NAME: Final[str] = "x" * 65
LONGEST_NAME: Final[str] = "y" * 64
LONG_MESSAGE_CHARS: Final[int] = 2_000
# Never created or read: the window tests show no saved pictures.
DOWNLOADS_ROOT: Final[Path] = Path("window-test-downloads")
FINISHED_AT: Final[datetime] = datetime(2026, 12, 7, 18, 0, 0)
JOB: Final[ScrapeJob] = ScrapeJob(
    "https://example.com/", FetchMode.HTTP, ExtractMode.AUTO, frozenset({DatasetKind.LINKS}),
    "", (), "", 1, 1.0,
)


class WindowParts:
    """A main window built around new panels, with the panels kept for checks.

    Attributes:
        url_bar: The address bar given to the window.
        setup: The setup panel given to the window.
        results: The results panel given to the window.
        log: The activity log given to the window.
        status: The status bar given to the window.
        window: The window under test.
    """

    def __init__(self) -> None:
        """Build the panels and the window around them."""
        self.url_bar = UrlBar()
        self.setup = SetupPanel(SelectorFieldsEditor())
        self.results = ResultsPanel(PreviewPanel(), ThumbnailCache(DOWNLOADS_ROOT))
        self.log = LogPanel()
        self.status = RunStatusBar()
        self.window = MainWindow(self.url_bar, self.setup, self.results, self.log, self.status)


@pytest.fixture
def parts(qtbot: QtBot) -> WindowParts:
    """Hand a test a new window whose widgets are closed and deleted afterwards.

    Args:
        qtbot: pytest-qt's helper, which owns the window.

    Returns:
        The window and the panels it was given.
    """
    built = WindowParts()
    qtbot.addWidget(built.window)
    return built


class TestMainWindow:
    """Checks the layout, the header buttons, the recipe name and closing."""

    def test_layout_holds_the_given_panels(self, parts: WindowParts) -> None:
        """Every panel sits in the window: setup and results side by side, log below."""
        window = parts.window
        workspace = window.findChild(QSplitter, "workspaceSplitter")
        body = window.findChild(QSplitter, "logSplitter")
        assert isinstance(workspace, QSplitter)
        assert isinstance(body, QSplitter)
        assert workspace.orientation() is Qt.Orientation.Horizontal
        assert workspace.widget(0) is parts.setup
        assert workspace.widget(1) is parts.results
        assert body.widget(0) is workspace
        assert body.widget(1) is parts.log
        assert window.isAncestorOf(parts.url_bar)
        assert window.statusBar() is parts.status

    def test_title_and_sizes(self, parts: WindowParts) -> None:
        """The window is called Web Scraper and cannot shrink below its minimum."""
        window = parts.window
        title = window.findChild(QLabel, "appTitle")
        assert window.windowTitle() == "Web Scraper"
        assert isinstance(title, QLabel)
        assert title.text() == "Web Scraper"
        assert window.minimumWidth() == MIN_WIDTH
        assert window.minimumHeight() == MIN_HEIGHT
        assert window.width() >= MIN_WIDTH

    def test_splitter_starts_with_a_narrow_setup_panel(
        self, parts: WindowParts, qtbot: QtBot
    ) -> None:
        """Shown, the setup panel is narrower than the results and the log is shorter."""
        parts.window.show()
        qtbot.waitExposed(parts.window)
        assert parts.setup.width() < parts.results.width()
        assert parts.log.height() < parts.results.height()

    def test_header_buttons_emit_their_signals(self, parts: WindowParts, qtbot: QtBot) -> None:
        """Each header button emits its own signal and only that one."""
        window = parts.window
        pairs: tuple[tuple[str, SignalInstance], ...] = (
            ("openRecipeButton", window.open_recipe_requested),
            ("saveRecipeButton", window.save_recipe_requested),
            ("historyButton", window.history_requested),
            ("workFolderButton", window.work_folder_requested),
            ("themeButton", window.theme_toggle_requested),
        )
        for name, signal in pairs:
            button = window.findChild(QPushButton, name)
            assert isinstance(button, QPushButton)
            with ExitStack() as stack:
                for _, other in pairs:
                    if other is not signal:
                        stack.enter_context(qtbot.assertNotEmitted(other))
                with qtbot.waitSignal(signal, timeout=SIGNAL_TIMEOUT_MS):
                    QTest.mouseClick(button, Qt.MouseButton.LeftButton)

    def test_theme_button_is_explained(self, parts: WindowParts) -> None:
        """The symbol-only theme button has a tooltip saying what it does."""
        button = parts.window.findChild(QPushButton, "themeButton")
        assert isinstance(button, QPushButton)
        assert "theme" in button.toolTip()

    def test_work_folder_button_sits_next_to_history(self, parts: WindowParts) -> None:
        """"Work folder" follows History in the header, in the same plain style."""
        history = parts.window.findChild(QPushButton, "historyButton")
        folder = parts.window.findChild(QPushButton, "workFolderButton")
        assert isinstance(history, QPushButton) and isinstance(folder, QPushButton)
        assert folder.text() == "Work folder"
        assert folder.property("role") == history.property("role")
        assert folder.parentWidget() is history.parentWidget()
        assert "folder" in folder.toolTip()

    def test_set_recipe_name(self, parts: WindowParts) -> None:
        """The header shows the recipe's name, and "Unsaved recipe" when it is empty."""
        label = parts.window.findChild(QLabel, "recipeName")
        assert isinstance(label, QLabel)
        assert label.text() == NO_RECIPE_TEXT
        parts.window.set_recipe_name("  books catalogue ")
        assert label.text() == "books catalogue"
        parts.window.set_recipe_name("")
        assert label.text() == NO_RECIPE_TEXT

    def test_edited_recipe_name(self, parts: WindowParts) -> None:
        """An edited recipe reads "<name> (edited)", even at the longest name; none stays unsaved."""
        label = parts.window.findChild(QLabel, "recipeName")
        assert isinstance(label, QLabel)
        parts.window.set_recipe_name("books", edited=True)
        assert label.text() == "books (edited)"
        assert label.toolTip() == "books (edited)"
        parts.window.set_recipe_name(LONGEST_NAME, edited=True)
        assert label.text() == f"{LONGEST_NAME} (edited)"
        parts.window.set_recipe_name("books")
        assert label.text() == "books"
        parts.window.set_recipe_name("", edited=True)
        assert label.text() == NO_RECIPE_TEXT

    def test_long_status_message_keeps_the_window_size(
        self, parts: WindowParts, qtbot: QtBot
    ) -> None:
        """A 2,000-character run message neither widens the window nor its minimum."""
        window = parts.window
        window.show()
        qtbot.waitExposed(window)
        before = window.minimumSizeHint()
        width = window.width()
        message = "The site's robots.txt does not allow " + "b" * LONG_MESSAGE_CHARS
        result = ScrapeResult(JOB, RunStatus.BLOCKED, (), 0, message, FINISHED_AT, FINISHED_AT)
        parts.status.show_result(result)
        assert window.minimumSizeHint().width() == before.width()
        assert window.width() == width
        assert window.minimumSizeHint().width() <= MIN_WIDTH

    def test_too_long_recipe_name_is_refused(self, parts: WindowParts) -> None:
        """A name longer than any recipe name raises and leaves the header alone."""
        with pytest.raises(ValueError, match="at most"):
            parts.window.set_recipe_name(TOO_LONG_NAME)
        label = parts.window.findChild(QLabel, "recipeName")
        assert isinstance(label, QLabel)
        assert label.text() == NO_RECIPE_TEXT

    def test_closing_emits_closing_then_closes(self, parts: WindowParts, qtbot: QtBot) -> None:
        """Closing the window emits ``closing`` and the window then closes."""
        parts.window.show()
        qtbot.waitExposed(parts.window)
        with qtbot.waitSignal(parts.window.closing, timeout=SIGNAL_TIMEOUT_MS):
            assert parts.window.close()
        assert not parts.window.isVisible()
