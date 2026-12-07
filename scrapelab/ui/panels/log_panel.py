from collections import deque
from typing import Final

from PySide6.QtCore import Property, Qt, QTimer
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QVBoxLayout, QWidget

from scrapelab.core.limits import MAX_LOG_LINES
from scrapelab.core.models import LogEntry, LogLevel

TITLE: Final[str] = "ACTIVITY"
TIME_FORMAT: Final[str] = "%H:%M:%S"
LEVEL_WIDTH: Final[int] = max(len(level.name) for level in LogLevel)
COLUMN_GAP: Final[str] = "  "
MARGIN_X: Final[int] = 16
MARGIN_TOP: Final[int] = 10
MARGIN_BOTTOM: Final[int] = 12
SPACING: Final[int] = 6
MIN_VIEW_HEIGHT: Final[int] = 96


class LogPanel(QWidget):
    """Shows the activity log, one plain-text line per entry, newest at the bottom.

    Each line reads ``HH:MM:SS  LEVEL  message``. Messages are inserted as plain text,
    so HTML in them is shown as typed and never interpreted. Only the last
    ``MAX_LOG_LINES`` lines are kept, and the view scrolls to the newest one.

    The colours come from the theme's style sheet through the Qt properties below, set
    with ``qproperty-...`` on the object name ``logPanel``. An invalid colour (no theme
    applied) means the palette's text colour. When the theme changes, the kept lines
    are coloured again.

    Attributes:
        time_color: Colour of the time stamp.
        info_color: Colour of the level and message of an INFO line.
        warning_color: Colour of the level and message of a WARNING line.
        error_color: Colour of the level and message of an ERROR line.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build an empty log.

        Args:
            parent: Qt parent widget, or ``None``.
        """
        super().__init__(parent)
        self.setObjectName("logPanel")
        self.setProperty("role", "sunken")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._entries: Final[deque[LogEntry]] = deque(maxlen=MAX_LOG_LINES)
        self._time_color: QColor = QColor()
        self._level_colors: Final[dict[LogLevel, QColor]] = {level: QColor() for level in LogLevel}
        self._view: Final[QPlainTextEdit] = QPlainTextEdit(self)
        self._recolour_timer: Final[QTimer] = QTimer(self)
        self._build()
        self._recolour_timer.setSingleShot(True)
        self._recolour_timer.timeout.connect(self._rewrite)

    def append(self, entry: LogEntry) -> None:
        """Add one line at the bottom and scroll to it.

        The oldest line is dropped once ``MAX_LOG_LINES`` lines are shown.

        Args:
            entry: The log entry to show.
        """
        self.ensurePolished()
        self._entries.append(entry)
        self._write(entry)
        scroll_bar = self._view.verticalScrollBar()
        scroll_bar.setValue(scroll_bar.maximum())

    def clear(self) -> None:
        """Remove every line."""
        self._entries.clear()
        self._view.clear()

    def _get_time_color(self) -> QColor:
        """Colour of the time stamp."""
        return QColor(self._time_color)

    def _set_time_color(self, color: QColor) -> None:
        """Change the time stamp colour and colour the kept lines again."""
        self._time_color = QColor(color)
        self._recolour_timer.start()

    def _get_info_color(self) -> QColor:
        """Colour of INFO lines."""
        return QColor(self._level_colors[LogLevel.INFO])

    def _set_info_color(self, color: QColor) -> None:
        """Change the colour of INFO lines."""
        self._set_level_color(LogLevel.INFO, color)

    def _get_warning_color(self) -> QColor:
        """Colour of WARNING lines."""
        return QColor(self._level_colors[LogLevel.WARNING])

    def _set_warning_color(self, color: QColor) -> None:
        """Change the colour of WARNING lines."""
        self._set_level_color(LogLevel.WARNING, color)

    def _get_error_color(self) -> QColor:
        """Colour of ERROR lines."""
        return QColor(self._level_colors[LogLevel.ERROR])

    def _set_error_color(self, color: QColor) -> None:
        """Change the colour of ERROR lines."""
        self._set_level_color(LogLevel.ERROR, color)

    time_color = Property(QColor, _get_time_color, _set_time_color)
    info_color = Property(QColor, _get_info_color, _set_info_color)
    warning_color = Property(QColor, _get_warning_color, _set_warning_color)
    error_color = Property(QColor, _get_error_color, _set_error_color)

    def _build(self) -> None:
        """Lay out the heading above the read-only text view."""
        title = QLabel(TITLE, self)
        title.setProperty("role", "section")
        self._view.setObjectName("logView")
        self._view.setReadOnly(True)
        self._view.setUndoRedoEnabled(False)
        self._view.setMaximumBlockCount(MAX_LOG_LINES)
        self._view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._view.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._view.setMinimumHeight(MIN_VIEW_HEIGHT)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(MARGIN_X, MARGIN_TOP, MARGIN_X, MARGIN_BOTTOM)
        layout.setSpacing(SPACING)
        layout.addWidget(title)
        layout.addWidget(self._view, 1)

    def _set_level_color(self, level: LogLevel, color: QColor) -> None:
        """Change the colour of one level and colour the kept lines again."""
        self._level_colors[level] = QColor(color)
        self._recolour_timer.start()

    def _write(self, entry: LogEntry) -> None:
        """Insert one entry as the last line, the time stamp and the rest in their colours."""
        cursor = QTextCursor(self._view.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not self._view.document().isEmpty():
            cursor.insertBlock()
        message = " ".join(entry.message.splitlines())
        level = entry.level.name.ljust(LEVEL_WIDTH)
        cursor.insertText(entry.at.strftime(TIME_FORMAT), self._format(self._time_color))
        body = f"{COLUMN_GAP}{level}{COLUMN_GAP}{message}"
        cursor.insertText(body, self._format(self._level_colors[entry.level]))

    def _rewrite(self) -> None:
        """Write every kept entry again, so all lines use the current colours."""
        self._view.clear()
        for entry in tuple(self._entries):
            self._write(entry)
        scroll_bar = self._view.verticalScrollBar()
        scroll_bar.setValue(scroll_bar.maximum())

    def _format(self, color: QColor) -> QTextCharFormat:
        """Character format in a colour, or in the palette's text colour when it is invalid."""
        text_format = QTextCharFormat()
        valid = color if color.isValid() else self.palette().color(self.foregroundRole())
        text_format.setForeground(valid)
        return text_format
