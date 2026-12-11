from datetime import datetime
from pathlib import Path
from typing import Final

import pytest
from PySide6.QtWidgets import QLabel, QMainWindow, QProgressBar, QWidget
from pytestqt.qtbot import QtBot

from scrapelab.core.limits import MAX_PAGES
from scrapelab.core.models import (
    Dataset,
    DatasetKind,
    DownloadResult,
    ExtractMode,
    FetchMode,
    RunStatus,
    ScrapeJob,
    ScrapeResult,
)
from scrapelab.ui.panels.elided_label import ElidedLabel
from scrapelab.ui.panels.run_status_bar import RunStatusBar

PAGE: Final[str] = "https://books.example.com/"
STARTED: Final[datetime] = datetime(2026, 12, 7, 14, 2, 0)
FINISHED: Final[datetime] = datetime(2026, 12, 7, 14, 3, 0)
JOB: Final[ScrapeJob] = ScrapeJob(
    PAGE, FetchMode.HTTP, ExtractMode.AUTO, frozenset({DatasetKind.LINKS}), "", (), "", 5, 2.0
)
LINKS: Final[Dataset] = Dataset(
    "Links", DatasetKind.LINKS, ("page_url", "href"), ((PAGE, "a"), (PAGE, "b"), (PAGE, "c"))
)
EXPECTED_WORDS: Final[dict[RunStatus, str]] = {
    RunStatus.COMPLETED: "Finished",
    RunStatus.PAGE_LIMIT: "Finished at the page limit",
    RunStatus.CANCELLED: "Stopped",
    RunStatus.BLOCKED: "Refused by robots.txt",
    RunStatus.FAILED: "Failed",
}
LONG_MESSAGE_CHARS: Final[int] = 2_000
# Wide enough for the whole short message beside the other labels, whatever the font.
WINDOW_WIDTH: Final[int] = 2_400
WINDOW_HEIGHT: Final[int] = 200
ELLIPSIS: Final[str] = "…"
SHORT_MESSAGE: Final[str] = "Refused before the first page."
DOWNLOAD_FOLDER: Final[Path] = Path("C:/Users/someone/scrapelab/downloads/20261208-101500")


class NoteProbe:
    """Tells whether the status bar's note shows its whole text, for ``waitUntil``."""

    def __init__(self, note: ElidedLabel) -> None:
        """Watch one note.

        Args:
            note: The status bar's note.
        """
        self._note = note

    def is_whole(self) -> bool:
        """Tell whether the note shows its whole text.

        Returns:
            True when the text shown is the whole text.
        """
        return self._note.text() == self._note.full_text

    def is_cut(self) -> bool:
        """Tell whether the note is shortened with an ellipsis.

        Returns:
            True when the text shown ends in "…".
        """
        return self._note.text().endswith(ELLIPSIS)


@pytest.fixture
def status_bar(qtbot: QtBot) -> RunStatusBar:
    """Hand a test a status bar that is closed after the test.

    Args:
        qtbot: pytest-qt's helper, which owns the widget.

    Returns:
        A new status bar in its idle state.
    """
    bar = RunStatusBar()
    qtbot.addWidget(bar)
    return bar


class TestRunStatusBar:
    """Checks the words, progress and counts the status bar shows."""

    def test_new_bar_is_ready(self, status_bar: RunStatusBar) -> None:
        """A new bar says "Ready" and shows no progress or rows."""
        assert self._label(status_bar, "statusWord").text() == "Ready"
        assert not self._progress(status_bar).isVisibleTo(status_bar)
        assert not self._label(status_bar, "rowLabel").isVisibleTo(status_bar)

    def test_progress_shows_page_n_of_m(self, status_bar: RunStatusBar) -> None:
        """Progress reads "Page n of m", fills the bar and says the run is going."""
        status_bar.show_progress(3, 5)
        progress = self._progress(status_bar)
        word = self._label(status_bar, "statusWord")
        assert self._label(status_bar, "pageLabel").text() == "Page 3 of 5"
        assert (progress.value(), progress.maximum()) == (3, 5)
        assert progress.isVisibleTo(status_bar)
        assert word.text() == "Running"
        assert word.property("tone") == "ok"
        assert self._note(status_bar).full_text == "Stops at 5 pages"

    @pytest.mark.parametrize(
        ("max_pages", "note"), [(1, "Stops at 1 page"), (2, "Stops at 2 pages")]
    )
    def test_page_limit_note_counts_in_words(
        self, status_bar: RunStatusBar, max_pages: int, note: str
    ) -> None:
        """The note names the page limit in the singular for one page, the plural above."""
        status_bar.show_progress(1, max_pages)
        assert self._note(status_bar).full_text == note

    def test_single_page_result_says_page(self, status_bar: RunStatusBar) -> None:
        """A run that downloaded one page reads "1 page", not "1 pages"."""
        status_bar.show_result(self._result(RunStatus.COMPLETED, 1, (LINKS,)))
        assert self._label(status_bar, "pageLabel").text() == "1 page"

    @pytest.mark.parametrize(
        ("page_number", "max_pages"), [(0, 5), (6, 5), (1, 0), (1, MAX_PAGES + 1)]
    )
    def test_impossible_progress_is_refused(
        self, status_bar: RunStatusBar, page_number: int, max_pages: int
    ) -> None:
        """A page outside 1..max_pages, or a limit outside 1..MAX_PAGES, is refused."""
        with pytest.raises(ValueError, match="between"):
            status_bar.show_progress(page_number, max_pages)

    def test_rows_are_counted_in_words(self, status_bar: RunStatusBar) -> None:
        """The row count reads naturally for one and for many rows."""
        status_bar.show_rows(1)
        assert self._label(status_bar, "rowLabel").text() == "1 row"
        status_bar.show_rows(60)
        assert self._label(status_bar, "rowLabel").text() == "60 rows"

    def test_negative_rows_are_refused(self, status_bar: RunStatusBar) -> None:
        """A negative row count is a programming error."""
        with pytest.raises(ValueError, match="negative"):
            status_bar.show_rows(-1)

    @pytest.mark.parametrize("status", list(RunStatus))
    def test_result_shows_a_word_per_status_and_the_message(
        self, status_bar: RunStatusBar, status: RunStatus
    ) -> None:
        """Each way a run can end has its own word, next to the result's message."""
        status_bar.show_progress(2, 5)
        status_bar.show_result(self._result(status, 2, (LINKS,)))
        assert self._label(status_bar, "statusWord").text() == EXPECTED_WORDS[status]
        assert self._note(status_bar).full_text == f"Run {status.value}."
        assert self._note(status_bar).toolTip() == f"Run {status.value}."
        assert self._label(status_bar, "pageLabel").text() == "2 pages"
        assert self._label(status_bar, "rowLabel").text() == "3 rows"
        assert not self._progress(status_bar).isVisibleTo(status_bar)

    def test_refused_run_says_nothing_was_downloaded(self, status_bar: RunStatusBar) -> None:
        """A run that fetched no page says so in red, without a row count."""
        status_bar.show_result(self._result(RunStatus.BLOCKED, 0, ()))
        word = self._label(status_bar, "statusWord")
        assert word.property("tone") == "bad"
        assert self._label(status_bar, "pageLabel").text() == "Nothing downloaded"
        assert not self._label(status_bar, "rowLabel").isVisibleTo(status_bar)

    def test_idle_resets_everything(self, status_bar: RunStatusBar) -> None:
        """After a run, "Ready" clears the progress, rows and note."""
        status_bar.show_progress(3, 5)
        status_bar.show_rows(60)
        status_bar.show_idle()
        assert self._label(status_bar, "statusWord").text() == "Ready"
        assert self._note(status_bar).full_text == ""
        assert self._note(status_bar).toolTip() == ""
        assert not self._progress(status_bar).isVisibleTo(status_bar)
        assert not self._label(status_bar, "rowLabel").isVisibleTo(status_bar)

    def test_starting_shows_a_word_and_nothing_else(self, status_bar: RunStatusBar) -> None:
        """Between pressing Run and the first report, the bar says "Starting…", not "Ready"."""
        status_bar.show_result(self._result(RunStatus.COMPLETED, 2, (LINKS,)))
        status_bar.show_starting()
        word = self._label(status_bar, "statusWord")
        assert word.text() == "Starting…"
        assert word.property("tone") == "ok"
        assert not self._label(status_bar, "pageLabel").isVisibleTo(status_bar)
        assert not self._progress(status_bar).isVisibleTo(status_bar)
        assert not self._label(status_bar, "rowLabel").isVisibleTo(status_bar)
        assert self._note(status_bar).full_text == ""

    def test_picking_shows_a_word_and_nothing_else(self, status_bar: RunStatusBar) -> None:
        """While the user picks a part of the page, the bar says so and shows nothing else."""
        status_bar.show_result(self._result(RunStatus.COMPLETED, 2, (LINKS,)))
        status_bar.show_picking()
        word = self._label(status_bar, "statusWord")
        assert word.text() == "Waiting for you to pick a part of the page"
        assert word.property("tone") == "warn"
        assert not self._label(status_bar, "pageLabel").isVisibleTo(status_bar)
        assert not self._progress(status_bar).isVisibleTo(status_bar)
        assert not self._label(status_bar, "rowLabel").isVisibleTo(status_bar)
        assert self._note(status_bar).full_text == ""

    def test_long_note_is_shortened_and_never_widens_the_window(self, qtbot: QtBot) -> None:
        """A 2,000-character message ends in "…" on screen and is whole in the tooltip."""
        window = self._window(qtbot)
        status_bar = self._bar(window)
        status_bar.show_result(self._blocked(SHORT_MESSAGE))
        qtbot.waitUntil(NoteProbe(self._note(status_bar)).is_whole)
        with_short_note = window.minimumSizeHint()
        message = "The site's robots.txt does not allow " + "b" * LONG_MESSAGE_CHARS
        status_bar.show_result(self._blocked(message))
        note = self._note(status_bar)
        qtbot.waitUntil(NoteProbe(note).is_cut)
        assert note.toolTip() == message
        assert note.full_text == message
        assert note.fontMetrics().horizontalAdvance(note.text()) <= note.width()
        assert note.mapTo(window, note.rect().topRight()).x() < WINDOW_WIDTH
        assert window.minimumSizeHint() == with_short_note
        assert window.width() == WINDOW_WIDTH

    def test_note_is_shortened_again_when_the_window_narrows(self, qtbot: QtBot) -> None:
        """A note that fits a wide window is cut when the window narrows, and whole again."""
        window = self._window(qtbot)
        status_bar = self._bar(window)
        status_bar.show_result(self._blocked(SHORT_MESSAGE))
        note = self._note(status_bar)
        probe = NoteProbe(note)
        qtbot.waitUntil(probe.is_whole)
        # Room for half the note beside the rest of the bar.
        narrow = window.minimumSizeHint().width() + note.sizeHint().width() // 2
        window.resize(narrow, WINDOW_HEIGHT)
        qtbot.waitUntil(probe.is_cut)
        window.resize(WINDOW_WIDTH, WINDOW_HEIGHT)
        qtbot.waitUntil(probe.is_whole)

    @staticmethod
    def _window(qtbot: QtBot) -> QMainWindow:
        """Make a shown window ``WINDOW_WIDTH`` wide with a new status bar of its own."""
        window = QMainWindow()
        qtbot.addWidget(window)
        window.setCentralWidget(QWidget(window))
        window.setStatusBar(RunStatusBar(window))
        window.resize(WINDOW_WIDTH, WINDOW_HEIGHT)
        window.show()
        qtbot.waitExposed(window)
        return window

    @staticmethod
    def _bar(window: QMainWindow) -> RunStatusBar:
        """The status bar of a window made by ``_window``."""
        status_bar = window.statusBar()
        assert isinstance(status_bar, RunStatusBar)
        return status_bar

    @staticmethod
    def _blocked(message: str) -> ScrapeResult:
        """A run refused by robots.txt before any page, with the given message."""
        return ScrapeResult(JOB, RunStatus.BLOCKED, (), 0, message, STARTED, FINISHED)

    @staticmethod
    def _result(status: RunStatus, pages: int, datasets: tuple[Dataset, ...]) -> ScrapeResult:
        """A finished run with a message naming its status."""
        message = f"Run {status.value}."
        return ScrapeResult(JOB, status, datasets, pages, message, STARTED, FINISHED)

    @staticmethod
    def _label(status_bar: RunStatusBar, name: str) -> QLabel:
        """One of the bar's labels, by object name."""
        label = status_bar.findChild(QLabel, name)
        assert label is not None
        return label

    @staticmethod
    def _note(status_bar: RunStatusBar) -> ElidedLabel:
        """The bar's note on the right."""
        note = status_bar.findChild(ElidedLabel, "statusNote")
        assert note is not None
        return note

    @staticmethod
    def _progress(status_bar: RunStatusBar) -> QProgressBar:
        """The bar's progress indicator."""
        progress = status_bar.findChild(QProgressBar, "runProgress")
        assert progress is not None
        return progress


class TestDownloadStatus:
    """Checks what the status bar shows while a dataset's files are saved, and after."""

    def test_saving_keeps_the_row_count(self, status_bar: RunStatusBar) -> None:
        """"Saving files" replaces the word and the page, but the rows stay as they were."""
        status_bar.show_result(TestRunStatusBar._result(RunStatus.COMPLETED, 2, (LINKS,)))
        status_bar.show_saving()
        word = TestRunStatusBar._label(status_bar, "statusWord")
        assert word.text() == "Saving files"
        assert word.property("tone") == "ok"
        assert not TestRunStatusBar._label(status_bar, "pageLabel").isVisibleTo(status_bar)
        assert not TestRunStatusBar._progress(status_bar).isVisibleTo(status_bar)
        rows = TestRunStatusBar._label(status_bar, "rowLabel")
        assert rows.isVisibleTo(status_bar)
        assert rows.text() == "3 rows"
        assert TestRunStatusBar._note(status_bar).full_text == ""

    def test_file_progress_shows_file_n_of_m(self, status_bar: RunStatusBar) -> None:
        """Progress reads "File n of m" and fills the bar; the row count is kept."""
        status_bar.show_rows(60)
        status_bar.show_file_progress(3, 20)
        progress = TestRunStatusBar._progress(status_bar)
        assert TestRunStatusBar._label(status_bar, "statusWord").text() == "Saving files"
        assert TestRunStatusBar._label(status_bar, "pageLabel").text() == "File 3 of 20"
        assert (progress.value(), progress.maximum()) == (3, 20)
        assert progress.isVisibleTo(status_bar)
        assert TestRunStatusBar._label(status_bar, "rowLabel").text() == "60 rows"

    def test_more_files_than_pages_are_allowed(self, status_bar: RunStatusBar) -> None:
        """A download may have more files than a run may have pages."""
        status_bar.show_file_progress(150, MAX_PAGES * 4)
        page = TestRunStatusBar._label(status_bar, "pageLabel")
        assert page.text() == f"File 150 of {MAX_PAGES * 4}"

    @pytest.mark.parametrize(("file_number", "file_count"), [(0, 5), (6, 5), (1, 0), (-1, -1)])
    def test_impossible_file_progress_is_refused(
        self, status_bar: RunStatusBar, file_number: int, file_count: int
    ) -> None:
        """A file outside 1..file_count, or no file to save at all, is refused."""
        with pytest.raises(ValueError, match="file_"):
            status_bar.show_file_progress(file_number, file_count)

    @pytest.mark.parametrize(
        ("saved", "cancelled", "word", "tone"),
        [
            (3, False, "Files saved", "neutral"),
            (0, False, "No files saved", "warn"),
            (2, True, "Stopped", "warn"),
            (0, True, "Stopped", "warn"),
        ],
    )
    def test_result_word_says_how_saving_ended(
        self, status_bar: RunStatusBar, saved: int, cancelled: bool, word: str, tone: str
    ) -> None:
        """The word is "Stopped" when stopped, else "No files saved" or "Files saved"."""
        status_bar.show_rows(3)
        status_bar.show_file_progress(1, 3)
        status_bar.show_download_result(self._download(saved, cancelled, "It ended."))
        label = TestRunStatusBar._label(status_bar, "statusWord")
        assert label.text() == word
        assert label.property("tone") == tone
        assert not TestRunStatusBar._progress(status_bar).isVisibleTo(status_bar)
        assert TestRunStatusBar._label(status_bar, "rowLabel").text() == "3 rows"

    @pytest.mark.parametrize(("saved", "text"), [(1, "1 file"), (12, "12 files")])
    def test_result_counts_the_saved_files(
        self, status_bar: RunStatusBar, saved: int, text: str
    ) -> None:
        """Beside the word stands the number of files saved, in the singular for one."""
        status_bar.show_download_result(self._download(saved, False, "It ended."))
        page = TestRunStatusBar._label(status_bar, "pageLabel")
        assert page.isVisibleTo(status_bar)
        assert page.text() == text

    def test_no_file_saved_shows_no_count(self, status_bar: RunStatusBar) -> None:
        """When nothing was saved, the word says so and no count stands beside it."""
        status_bar.show_download_result(self._download(0, False, "Nothing could be saved."))
        assert not TestRunStatusBar._label(status_bar, "pageLabel").isVisibleTo(status_bar)

    def test_note_is_the_message_when_it_names_the_folder(self, status_bar: RunStatusBar) -> None:
        """A message that names the folder is the whole note, and its tooltip."""
        message = f"Saved 3 files to {DOWNLOAD_FOLDER}."
        status_bar.show_download_result(self._download(3, False, message))
        note = TestRunStatusBar._note(status_bar)
        assert note.full_text == message
        assert note.toolTip() == message

    def test_note_adds_the_folder_when_the_message_does_not_name_it(
        self, status_bar: RunStatusBar
    ) -> None:
        """A message without the folder is followed by it, so the user knows where to look."""
        status_bar.show_download_result(self._download(3, False, "Saved 3 files."))
        note = TestRunStatusBar._note(status_bar)
        assert note.full_text == f"Saved 3 files. Folder: {DOWNLOAD_FOLDER}"
        assert note.toolTip() == note.full_text

    def test_long_result_note_is_shortened(self, qtbot: QtBot) -> None:
        """A long message is cut with "…" on screen and kept whole in the tooltip."""
        window = TestRunStatusBar._window(qtbot)
        status_bar = TestRunStatusBar._bar(window)
        message = f"Saved 3 files to {DOWNLOAD_FOLDER}; " + "c" * LONG_MESSAGE_CHARS
        status_bar.show_download_result(self._download(3, False, message))
        note = TestRunStatusBar._note(status_bar)
        qtbot.waitUntil(NoteProbe(note).is_cut)
        assert note.toolTip() == message
        assert window.width() == WINDOW_WIDTH

    def test_failed_download_says_failed(self, status_bar: RunStatusBar) -> None:
        """An unexpected error shows "Failed" in red with the sentence; rows are kept."""
        status_bar.show_rows(4)
        status_bar.show_file_progress(2, 4)
        status_bar.show_download_failed("Saving the files stopped with an unexpected error.")
        word = TestRunStatusBar._label(status_bar, "statusWord")
        assert word.text() == "Failed"
        assert word.property("tone") == "bad"
        assert not TestRunStatusBar._progress(status_bar).isVisibleTo(status_bar)
        assert not TestRunStatusBar._label(status_bar, "pageLabel").isVisibleTo(status_bar)
        assert TestRunStatusBar._label(status_bar, "rowLabel").text() == "4 rows"
        assert "unexpected error" in TestRunStatusBar._note(status_bar).full_text

    @staticmethod
    def _download(saved: int, cancelled: bool, message: str) -> DownloadResult:
        """A download that saved ``saved`` files and could not save one more."""
        return DownloadResult(LINKS, DOWNLOAD_FOLDER, saved, 0, 1, cancelled, message)
