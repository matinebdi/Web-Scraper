from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QStatusBar, QWidget

from scrapelab.core.limits import MAX_PAGES
from scrapelab.core.models import RunStatus, ScrapeResult
from scrapelab.ui.panels.elided_label import ElidedLabel

READY_TEXT: Final[str] = "Ready"
STARTING_TEXT: Final[str] = "Starting…"
RUNNING_TEXT: Final[str] = "Running"
NOTHING_DOWNLOADED_TEXT: Final[str] = "Nothing downloaded"
PROGRESS_WIDTH: Final[int] = 160
WIDGET_SPACING: Final[int] = 20
PROGRESS_SPACING: Final[int] = 8
MARGIN_X: Final[int] = 14
MARGIN_Y: Final[int] = 3
STATUS_WORDS: Final[Mapping[RunStatus, str]] = MappingProxyType(
    {
        RunStatus.COMPLETED: "Finished",
        RunStatus.PAGE_LIMIT: "Finished at the page limit",
        RunStatus.CANCELLED: "Stopped",
        RunStatus.BLOCKED: "Refused by robots.txt",
        RunStatus.FAILED: "Failed",
    }
)
STATUS_TONES: Final[Mapping[RunStatus, str]] = MappingProxyType(
    {
        RunStatus.COMPLETED: "neutral",
        RunStatus.PAGE_LIMIT: "neutral",
        RunStatus.CANCELLED: "warn",
        RunStatus.BLOCKED: "bad",
        RunStatus.FAILED: "bad",
    }
)


class RunStatusBar(QStatusBar):
    """Shows the state of the run: status word, page progress, row count and a note.

    The labels carry object names a test or a style sheet can find: ``statusWord`` (with
    the ``status`` role and a ``tone``), ``pageLabel``, ``runProgress``, ``rowLabel``
    and ``statusNote``, the last one on the right-hand side. The note is shortened with
    "…" to the width left for it, never widening the window, and its tooltip holds the
    whole text.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the status bar in its idle state.

        Args:
            parent: Qt parent widget, or ``None``.
        """
        super().__init__(parent)
        self.setObjectName("runStatusBar")
        self.setSizeGripEnabled(False)
        self._word: Final[QLabel] = QLabel(self)
        self._page: Final[QLabel] = QLabel(self)
        self._progress: Final[QProgressBar] = QProgressBar(self)
        self._rows: Final[QLabel] = QLabel(self)
        self._note: Final[ElidedLabel] = ElidedLabel(self)
        self._build()
        self.show_idle()

    def show_progress(self, page_number: int, max_pages: int) -> None:
        """Show that the run is working on a page.

        Args:
            page_number: The page now being worked on, from 1 to ``max_pages``.
            max_pages: The run's page limit, from 1 to ``MAX_PAGES``.

        Raises:
            ValueError: If either number is out of its range.
        """
        if not 1 <= max_pages <= MAX_PAGES:
            raise ValueError(f"max_pages must be between 1 and {MAX_PAGES}, got {max_pages}")
        if not 1 <= page_number <= max_pages:
            raise ValueError(f"page_number must be between 1 and {max_pages}, got {page_number}")
        self._set_word(RUNNING_TEXT, "ok")
        self._page.setText(f"Page {page_number} of {max_pages}")
        self._page.setVisible(True)
        self._progress.setRange(0, max_pages)
        self._progress.setValue(page_number)
        self._progress.setVisible(True)
        note = "Stops at 1 page" if max_pages == 1 else f"Stops at {max_pages} pages"
        self._note.set_full_text(note)

    def show_rows(self, row_count: int) -> None:
        """Show how many rows the run has collected.

        Args:
            row_count: Rows across all datasets, not negative.

        Raises:
            ValueError: If ``row_count`` is negative.
        """
        if row_count < 0:
            raise ValueError(f"row_count must not be negative, got {row_count}")
        self._rows.setText("1 row" if row_count == 1 else f"{row_count} rows")
        self._rows.setVisible(True)

    def show_result(self, result: ScrapeResult) -> None:
        """Show how a run ended: a word for its status, its pages and its message.

        A run that downloaded nothing shows "Nothing downloaded" and no row count.

        Args:
            result: The outcome of the run.
        """
        self._set_word(STATUS_WORDS[result.status], STATUS_TONES[result.status])
        self._progress.setVisible(False)
        self._page.setVisible(True)
        pages = result.pages_scraped
        if pages == 0:
            self._page.setText(NOTHING_DOWNLOADED_TEXT)
            self._rows.setVisible(False)
        else:
            self._page.setText("1 page" if pages == 1 else f"{pages} pages")
            self.show_rows(sum(len(dataset.rows) for dataset in result.datasets))
        self._note.set_full_text(result.message)

    def show_idle(self) -> None:
        """Reset to "Ready" with no progress, rows or note."""
        self._set_word(READY_TEXT, "neutral")
        self._clear_details()

    def show_starting(self) -> None:
        """Show "Starting…" with no progress, rows or note, until the run first reports."""
        self._set_word(STARTING_TEXT, "ok")
        self._clear_details()

    def _clear_details(self) -> None:
        """Hide the page, the progress bar and the row count, and empty the note."""
        self._page.clear()
        self._page.setVisible(False)
        self._progress.reset()
        self._progress.setVisible(False)
        self._rows.clear()
        self._rows.setVisible(False)
        self._note.set_full_text("")

    def _build(self) -> None:
        """Place the labels and the progress bar in one row; the note sits on the right."""
        self._word.setObjectName("statusWord")
        self._word.setProperty("role", "status")
        self._page.setObjectName("pageLabel")
        self._progress.setObjectName("runProgress")
        self._progress.setTextVisible(False)
        self._progress.setFixedWidth(PROGRESS_WIDTH)
        self._rows.setObjectName("rowLabel")
        self._note.setObjectName("statusNote")
        self._note.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        # The gap on the right is the holder's margin: a style sheet may reset the
        # label's own contents margins when the bar is moved into the window.
        note_holder = QWidget(self)
        note_layout = QHBoxLayout(note_holder)
        note_layout.setContentsMargins(0, 0, MARGIN_X, 0)
        note_layout.addWidget(self._note)
        row = QWidget(self)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(MARGIN_X, MARGIN_Y, 0, MARGIN_Y)
        layout.setSpacing(WIDGET_SPACING)
        layout.addWidget(self._word)
        progress = QHBoxLayout()
        progress.setSpacing(PROGRESS_SPACING)
        progress.addWidget(self._page)
        progress.addWidget(self._progress)
        layout.addLayout(progress)
        layout.addWidget(self._rows)
        layout.addStretch(1)
        self.addWidget(row, 1)
        self.addPermanentWidget(note_holder)

    def _set_word(self, text: str, tone: str) -> None:
        """Change the status word and its colour."""
        self._word.setText(text)
        self._word.setProperty("tone", tone)
        self._word.style().unpolish(self._word)
        self._word.style().polish(self._word)
