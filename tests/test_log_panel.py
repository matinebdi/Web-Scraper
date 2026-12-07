from datetime import datetime, timedelta
from typing import Final

import pytest
from PySide6.QtGui import QColor, QFont, QPalette, QTextCursor
from PySide6.QtWidgets import QApplication, QPlainTextEdit
from pytestqt.qtbot import QtBot

from scrapelab.core.limits import MAX_LOG_LINES
from scrapelab.core.models import LogEntry, LogLevel
from scrapelab.ui.app.theme import Theme
from scrapelab.ui.app.theme_manager import COLOURS, ThemeManager
from scrapelab.ui.panels.log_panel import LogPanel

START: Final[datetime] = datetime(2026, 12, 7, 14, 2, 11)
ERROR_COLOUR: Final[str] = "#9A2418"
INFO_COLOUR: Final[str] = "#17201E"
PANEL_WIDTH: Final[int] = 600
PANEL_HEIGHT: Final[int] = 160


@pytest.fixture
def log_panel(qtbot: QtBot) -> LogPanel:
    """Hand a test an empty log panel that is closed after the test.

    Args:
        qtbot: pytest-qt's helper, which owns the widget.

    Returns:
        A new, empty log panel.
    """
    panel = LogPanel()
    qtbot.addWidget(panel)
    return panel


class TestLogPanel:
    """Checks the wording, limit, scrolling and colours of the activity log."""

    def test_line_shows_time_level_and_message(self, log_panel: LogPanel) -> None:
        """One entry becomes one ``HH:MM:SS  LEVEL  message`` line."""
        log_panel.append(LogEntry(START, LogLevel.WARNING, "Picture skipped"))
        assert self._lines(log_panel) == ["14:02:11  WARNING  Picture skipped"]

    def test_levels_line_up(self, log_panel: LogPanel) -> None:
        """Short level names are padded so messages start in one column."""
        log_panel.append(LogEntry(START, LogLevel.INFO, "first"))
        log_panel.append(LogEntry(START, LogLevel.ERROR, "second"))
        first, second = self._lines(log_panel)
        assert first.index("first") == second.index("second")
        assert first.startswith("14:02:11  INFO ")

    def test_html_in_a_message_is_shown_as_typed(self, log_panel: LogPanel) -> None:
        """Markup in a message is plain text, never interpreted."""
        message = "<b>bold</b> <img src=x onerror=alert(1)> &amp;"
        log_panel.append(LogEntry(START, LogLevel.ERROR, message))
        assert self._lines(log_panel)[0].endswith(message)

    def test_line_breaks_in_a_message_stay_on_one_line(self, log_panel: LogPanel) -> None:
        """A message with line breaks still takes exactly one line."""
        log_panel.append(LogEntry(START, LogLevel.INFO, "one\ntwo\r\nthree"))
        assert self._lines(log_panel) == ["14:02:11  INFO     one two three"]

    def test_only_the_last_lines_are_kept(self, log_panel: LogPanel) -> None:
        """Past ``MAX_LOG_LINES`` lines the oldest are dropped."""
        extra = 5
        for number in range(MAX_LOG_LINES + extra):
            log_panel.append(LogEntry(START, LogLevel.INFO, f"line {number}"))
        lines = self._lines(log_panel)
        assert len(lines) == MAX_LOG_LINES
        assert lines[0].endswith(f"line {extra}")
        assert lines[-1].endswith(f"line {MAX_LOG_LINES + extra - 1}")

    def test_view_scrolls_to_the_newest_line(self, log_panel: LogPanel, qtbot: QtBot) -> None:
        """After many lines the view shows the bottom of the log."""
        log_panel.resize(PANEL_WIDTH, PANEL_HEIGHT)
        log_panel.show()
        qtbot.waitExposed(log_panel)
        for second in range(50):
            log_panel.append(LogEntry(START + timedelta(seconds=second), LogLevel.INFO, "x"))
        scroll_bar = self._view(log_panel).verticalScrollBar()
        assert scroll_bar.maximum() > 0
        assert scroll_bar.value() == scroll_bar.maximum()

    def test_clear_empties_the_log(self, log_panel: LogPanel) -> None:
        """After clearing, no line is left."""
        log_panel.append(LogEntry(START, LogLevel.INFO, "x"))
        log_panel.clear()
        assert self._lines(log_panel) == []

    def test_lines_use_the_level_colours(self, log_panel: LogPanel) -> None:
        """Each line is drawn in the colour its level is given, also after a change."""
        log_panel.setProperty("info_color", QColor(INFO_COLOUR))
        log_panel.setProperty("error_color", QColor(ERROR_COLOUR))
        log_panel.append(LogEntry(START, LogLevel.INFO, "fine"))
        log_panel.append(LogEntry(START, LogLevel.ERROR, "broken"))
        assert self._message_colour(log_panel, 0) == INFO_COLOUR
        assert self._message_colour(log_panel, 1) == ERROR_COLOUR
        log_panel.setProperty("error_color", QColor(INFO_COLOUR))
        QApplication.processEvents()
        assert self._message_colour(log_panel, 1) == INFO_COLOUR
        assert self._lines(log_panel)[1].endswith("broken")

    def test_theme_sets_the_colours(self, log_panel: LogPanel, qapp: QApplication) -> None:
        """The theme's style sheet gives the panel its level colours."""
        style_name = qapp.style().name()
        palette = QPalette(qapp.palette())
        font = QFont(qapp.font())
        manager = ThemeManager(qapp, Theme.DARK)
        log_panel.append(LogEntry(START, LogLevel.ERROR, "broken"))
        colour = QColor(log_panel.property("error_color")).name().upper()
        qapp.setStyleSheet("")
        qapp.setPalette(palette)
        qapp.setFont(font)
        qapp.setStyle(style_name)
        assert manager.theme is Theme.DARK
        assert colour == COLOURS[Theme.DARK]["bad_text"]

    @staticmethod
    def _view(log_panel: LogPanel) -> QPlainTextEdit:
        """The panel's text area."""
        view = log_panel.findChild(QPlainTextEdit, "logView")
        assert view is not None
        return view

    def _lines(self, log_panel: LogPanel) -> list[str]:
        """The text of every line shown, top to bottom."""
        text = self._view(log_panel).toPlainText()
        return text.splitlines() if text else []

    def _message_colour(self, log_panel: LogPanel, line: int) -> str:
        """Colour of the last character of one line, as ``#RRGGBB``."""
        block = self._view(log_panel).document().findBlockByNumber(line)
        cursor = QTextCursor(block)
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        return cursor.charFormat().foreground().color().name().upper()
