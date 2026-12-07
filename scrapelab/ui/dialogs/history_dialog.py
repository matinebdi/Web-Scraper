from typing import Final

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from scrapelab.core.errors import StorageError
from scrapelab.core.limits import MAX_HISTORY_RECORDS
from scrapelab.core.models import RunRecord
from scrapelab.core.storage.history_store import HistoryStore
from scrapelab.ui.panels.run_status_bar import STATUS_WORDS

TITLE: Final[str] = "Run history"
SECTION_TEXT: Final[str] = "PAST RUNS, NEWEST FIRST"
HEADERS: Final[tuple[str, ...]] = ("When", "Address", "How it ended", "Pages", "Rows", "Duration")
WHEN_COLUMN: Final[int] = 0
ADDRESS_COLUMN: Final[int] = 1
NUMBER_COLUMNS: Final[frozenset[int]] = frozenset({3, 4, 5})
WHEN_FORMAT: Final[str] = "%Y-%m-%d %H:%M"
SECONDS_PER_MINUTE: Final[int] = 60
SECONDS_PER_HOUR: Final[int] = 3_600
CLEAR_TEXT: Final[str] = "Clear history"
CONFIRM_CLEAR_TEXT: Final[str] = "Confirm clear"
CLOSE_TEXT: Final[str] = "Close"
EMPTY_TEXT: Final[str] = "No runs yet. Every run you start is listed here, newest first."
READ_FAILED_TEXT: Final[str] = (
    "The run history could not be read: {error}. Clear history starts a new, empty one."
)
CONFIRM_TEXT: Final[str] = "Press Confirm clear to forget {runs}. This cannot be undone."
CONFIRM_DAMAGED_TEXT: Final[str] = "Press Confirm clear to remove the damaged history file."
CLEAR_FAILED_TEXT: Final[str] = "The run history could not be cleared: {error}."
CLEARED_TEXT: Final[str] = "The run history was cleared."
TONE_BAD: Final[str] = "bad"
TONE_WARN: Final[str] = "warn"
TONE_OK: Final[str] = "ok"
DIALOG_WIDTH: Final[int] = 860
DIALOG_HEIGHT: Final[int] = 460
MARGIN: Final[int] = 16
SPACING: Final[int] = 10
BUTTON_SPACING: Final[int] = 8


class HistoryDialog(QDialog):
    """Lists past runs, newest first, and can forget them all.

    The dialog is modal. Its read-only table shows, for each run, when it started, the
    address, how it ended (in the words of the status bar), the pages and rows it
    collected and how long it took. "Clear history" asks for confirmation inside the
    dialog: the button turns into "Confirm clear", and a second press clears the store.
    Every ``StorageError`` is shown as a red message inside the dialog; a damaged history
    can still be cleared.

    Child object names: ``historyTable``, ``historyEmpty``, ``historyMessage`` (role
    ``pill`` with a ``tone``), ``clearHistoryButton`` and ``closeButton``.
    """

    def __init__(self, store: HistoryStore, parent: QWidget | None = None) -> None:
        """Build the dialog and read the history.

        Args:
            store: The store the runs are read from and cleared with.
            parent: The window the dialog belongs to, or ``None``.
        """
        super().__init__(parent)
        self.setObjectName("historyDialog")
        self.setWindowTitle(TITLE)
        self.setModal(True)
        self.resize(DIALOG_WIDTH, DIALOG_HEIGHT)
        self._store: Final[HistoryStore] = store
        self._run_count: int = 0
        self._damaged: bool = False
        self._pending_clear: bool = False
        self._table: Final[QTableWidget] = QTableWidget(0, len(HEADERS), self)
        self._empty: Final[QLabel] = QLabel(EMPTY_TEXT, self)
        self._message: Final[QLabel] = QLabel(self)
        self._clear_button: Final[QPushButton] = QPushButton(CLEAR_TEXT, self)
        self._close_button: Final[QPushButton] = QPushButton(CLOSE_TEXT, self)
        self._build()
        self._clear_button.clicked.connect(self._clear_pressed)
        self._close_button.clicked.connect(self.accept)
        self._reload()

    def _build(self) -> None:
        """Lay out the heading, table, empty state, message and buttons."""
        section = QLabel(SECTION_TEXT, self)
        section.setProperty("role", "section")
        self._table.setObjectName("historyTable")
        self._table.setHorizontalHeaderLabels(list(HEADERS))
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setAlternatingRowColors(True)
        self._table.setWordWrap(False)
        self._table.verticalHeader().setVisible(False)
        header = self._table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(ADDRESS_COLUMN, QHeaderView.ResizeMode.Stretch)
        self._empty.setObjectName("historyEmpty")
        self._empty.setProperty("role", "hint")
        self._empty.setWordWrap(True)
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._message.setObjectName("historyMessage")
        self._message.setProperty("role", "pill")
        self._message.setWordWrap(True)
        self._clear_button.setObjectName("clearHistoryButton")
        self._clear_button.setAutoDefault(False)
        self._close_button.setObjectName("closeButton")
        self._close_button.setDefault(True)
        buttons = QHBoxLayout()
        buttons.setSpacing(BUTTON_SPACING)
        buttons.addWidget(self._clear_button)
        buttons.addStretch(1)
        buttons.addWidget(self._close_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
        layout.setSpacing(SPACING)
        layout.addWidget(section)
        layout.addWidget(self._table, 1)
        layout.addWidget(self._empty, 1)
        layout.addWidget(self._message)
        layout.addLayout(buttons)

    def _reload(self) -> None:
        """Read the runs again and fill the table, or show why they cannot be read."""
        self._hide_message()
        self._damaged = False
        try:
            records = self._store.records()[:MAX_HISTORY_RECORDS]
        except StorageError as error:
            records = ()
            self._damaged = True
            self._show_message(READ_FAILED_TEXT.format(error=error), TONE_BAD)
        self._run_count = len(records)
        self._table.setRowCount(0)
        self._table.setRowCount(len(records))
        for row, record in enumerate(records):
            self._fill_row(row, record)
        self._table.setVisible(bool(records))
        self._empty.setVisible(not records and not self._damaged)
        self._clear_button.setEnabled(bool(records) or self._damaged)

    def _fill_row(self, row: int, record: RunRecord) -> None:
        """Put one run into one table row."""
        texts = (
            self._when_text(record),
            record.start_url,
            STATUS_WORDS[record.status],
            str(record.pages_scraped),
            f"{record.row_count:,}",
            self._duration_text(record.duration_seconds),
        )
        for column, text in enumerate(texts):
            item = QTableWidgetItem(text)
            item.setToolTip(text)
            if column in NUMBER_COLUMNS:
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(row, column, item)

    def _clear_pressed(self) -> None:
        """Ask for confirmation on the first press; clear the history on the second."""
        if not self._pending_clear:
            self._pending_clear = True
            self._clear_button.setText(CONFIRM_CLEAR_TEXT)
            runs = "1 run" if self._run_count == 1 else f"all {self._run_count} runs"
            text = CONFIRM_DAMAGED_TEXT if self._damaged else CONFIRM_TEXT.format(runs=runs)
            self._show_message(text, TONE_WARN)
            return
        self._pending_clear = False
        self._clear_button.setText(CLEAR_TEXT)
        try:
            self._store.clear()
        except StorageError as error:
            self._show_message(CLEAR_FAILED_TEXT.format(error=error), TONE_BAD)
            return
        self._reload()
        if self._message.isHidden():
            self._show_message(CLEARED_TEXT, TONE_OK)

    def _show_message(self, text: str, tone: str) -> None:
        """Show a message in the given tone below the table."""
        self._message.setText(text)
        self._message.setProperty("tone", tone)
        self._message.style().unpolish(self._message)
        self._message.style().polish(self._message)
        self._message.setVisible(True)

    def _hide_message(self) -> None:
        """Hide the message below the table."""
        self._message.clear()
        self._message.setVisible(False)

    @staticmethod
    def _when_text(record: RunRecord) -> str:
        """Start time in local time, to the minute."""
        started = record.started_at
        local = started.astimezone() if started.tzinfo is not None else started
        return local.strftime(WHEN_FORMAT)

    @staticmethod
    def _duration_text(seconds: float) -> str:
        """Say how long a run took: seconds, minutes and seconds, or hours and minutes."""
        if seconds < SECONDS_PER_MINUTE:
            return f"{seconds:.1f} s"
        whole = int(seconds)
        if whole < SECONDS_PER_HOUR:
            return f"{whole // SECONDS_PER_MINUTE} min {whole % SECONDS_PER_MINUTE:02d} s"
        minutes = (whole % SECONDS_PER_HOUR) // SECONDS_PER_MINUTE
        return f"{whole // SECONDS_PER_HOUR} h {minutes:02d} min"
