from datetime import datetime
from pathlib import Path
from typing import Final

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QTableWidget, QWidget
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from scrapelab.core.models import RunRecord, RunStatus
from scrapelab.core.storage.history_store import HistoryStore
from scrapelab.ui.dialogs.history_dialog import HistoryDialog

LEFT: Final[Qt.MouseButton] = Qt.MouseButton.LeftButton
OLDER: Final[RunRecord] = RunRecord(
    datetime(2026, 12, 6, 9, 41), "https://en.wikipedia.org/wiki/S%26P_500", RunStatus.COMPLETED,
    1, 1_503, 4.25,
)
NEWER: Final[RunRecord] = RunRecord(
    datetime(2026, 12, 7, 14, 2), "https://books.toscrape.com/", RunStatus.PAGE_LIMIT,
    5, 100, 125.0,
)
ADDRESS_COLUMN: Final[int] = 1
STATUS_COLUMN: Final[int] = 2


@pytest.fixture
def store(tmp_path: Path) -> HistoryStore:
    """Hand a test a history holding two runs, the older one added first.

    Args:
        tmp_path: A fresh folder for this test.

    Returns:
        The store, writing ``tmp_path / "history.json"``.
    """
    history = HistoryStore(tmp_path / "history.json")
    history.add(OLDER)
    history.add(NEWER)
    return history


class HistoryDialogChecks:
    """Shared helpers of the history dialog tests."""

    @staticmethod
    def _open(qtbot: QtBot, store: HistoryStore) -> HistoryDialog:
        """Show a dialog for a store without blocking, closed after the test."""
        dialog = HistoryDialog(store)
        qtbot.addWidget(dialog)
        dialog.open()
        qtbot.waitExposed(dialog)
        return dialog

    @staticmethod
    def _child(dialog: HistoryDialog, kind: type[QWidget], name: str) -> QWidget:
        """One child of the dialog, by type and object name."""
        child = dialog.findChild(kind, name)
        assert child is not None, name
        return child

    def _table(self, dialog: HistoryDialog) -> QTableWidget:
        """The dialog's table of runs."""
        table = self._child(dialog, QTableWidget, "historyTable")
        assert isinstance(table, QTableWidget)
        return table

    def _row(self, dialog: HistoryDialog, row: int) -> list[str]:
        """The texts of one table row, left to right."""
        table = self._table(dialog)
        items = [table.item(row, column) for column in range(table.columnCount())]
        return [item.text() if item is not None else "" for item in items]

    def _message(self, dialog: HistoryDialog) -> QLabel:
        """The message label below the table."""
        message = self._child(dialog, QLabel, "historyMessage")
        assert isinstance(message, QLabel)
        return message


class TestHistoryDialogTable(HistoryDialogChecks):
    """Checks how past runs are listed."""

    def test_newest_run_comes_first(self, qtbot: QtBot, store: HistoryStore) -> None:
        """The run added last is the top row."""
        dialog = self._open(qtbot, store)
        table = self._table(dialog)
        assert table.rowCount() == 2
        assert self._row(dialog, 0)[ADDRESS_COLUMN] == NEWER.start_url
        assert self._row(dialog, 1)[ADDRESS_COLUMN] == OLDER.start_url

    def test_row_shows_every_column(self, qtbot: QtBot, store: HistoryStore) -> None:
        """A row gives the time, address, ending, pages, rows and duration."""
        dialog = self._open(qtbot, store)
        assert self._row(dialog, 0) == [
            "2026-12-07 14:02", NEWER.start_url, "Finished at the page limit", "5", "100",
            "2 min 05 s",
        ]
        assert self._row(dialog, 1)[STATUS_COLUMN:] == ["Finished", "1", "1,503", "4.2 s"]

    def test_table_is_read_only(self, qtbot: QtBot, store: HistoryStore) -> None:
        """No cell can be edited."""
        dialog = self._open(qtbot, store)
        table = self._table(dialog)
        assert table.editTriggers() == QTableWidget.EditTrigger.NoEditTriggers

    def test_empty_history_shows_a_friendly_hint(self, qtbot: QtBot, tmp_path: Path) -> None:
        """With no runs the dialog says that runs will be listed, and cannot be cleared."""
        dialog = self._open(qtbot, HistoryStore(tmp_path / "none.json"))
        empty = self._child(dialog, QLabel, "historyEmpty")
        assert isinstance(empty, QLabel)
        assert empty.isVisible()
        assert "No runs yet" in empty.text()
        assert not self._table(dialog).isVisible()
        assert not self._child(dialog, QPushButton, "clearHistoryButton").isEnabled()

    def test_damaged_file_is_reported_in_the_dialog(self, qtbot: QtBot, tmp_path: Path) -> None:
        """A history that is not valid JSON gives a red message, and can still be cleared."""
        file = tmp_path / "history.json"
        file.write_text("{not json", encoding="utf-8")
        dialog = self._open(qtbot, HistoryStore(file))
        message = self._message(dialog)
        assert message.isVisible()
        assert message.property("tone") == "bad"
        assert "could not be read" in message.text()
        assert self._child(dialog, QPushButton, "clearHistoryButton").isEnabled()

    def test_close_accepts(self, qtbot: QtBot, store: HistoryStore) -> None:
        """Close ends the dialog."""
        dialog = self._open(qtbot, store)
        with qtbot.waitSignal(dialog.accepted):
            QTest.mouseClick(self._child(dialog, QPushButton, "closeButton"), LEFT)
        assert not dialog.isVisible()


class TestHistoryDialogClear(HistoryDialogChecks):
    """Checks the in-dialog confirmation before the history is cleared."""

    def test_first_press_asks_for_confirmation(self, qtbot: QtBot, store: HistoryStore) -> None:
        """One press of Clear history changes the button and clears nothing."""
        dialog = self._open(qtbot, store)
        clear = self._child(dialog, QPushButton, "clearHistoryButton")
        assert isinstance(clear, QPushButton)
        QTest.mouseClick(clear, LEFT)
        assert clear.text() == "Confirm clear"
        assert "all 2 runs" in self._message(dialog).text()
        assert len(store.records()) == 2

    def test_second_press_clears(self, qtbot: QtBot, store: HistoryStore) -> None:
        """Confirm clear empties the store and the table."""
        dialog = self._open(qtbot, store)
        clear = self._child(dialog, QPushButton, "clearHistoryButton")
        assert isinstance(clear, QPushButton)
        QTest.mouseClick(clear, LEFT)
        QTest.mouseClick(clear, LEFT)
        assert store.records() == ()
        assert self._table(dialog).rowCount() == 0
        assert clear.text() == "Clear history"
        assert "was cleared" in self._message(dialog).text()

    def test_damaged_history_can_be_cleared(self, qtbot: QtBot, tmp_path: Path) -> None:
        """Clearing a damaged history removes the file and shows the empty state."""
        file = tmp_path / "history.json"
        file.write_text("[1, 2", encoding="utf-8")
        dialog = self._open(qtbot, HistoryStore(file))
        clear = self._child(dialog, QPushButton, "clearHistoryButton")
        QTest.mouseClick(clear, LEFT)
        QTest.mouseClick(clear, LEFT)
        assert not file.exists()
        assert self._child(dialog, QLabel, "historyEmpty").isVisible()
