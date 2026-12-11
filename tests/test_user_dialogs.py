from datetime import datetime
from pathlib import Path
from typing import Final

import pytest
from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QListWidget, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from scrapelab.core.models import ExportFormat
from scrapelab.core.storage.history_store import HistoryStore
from scrapelab.core.storage.job_codec import JobCodec
from scrapelab.core.storage.recipe_store import RecipeStore
from scrapelab.ui.dialogs.user_dialogs import (
    DOWNLOAD_COLUMN_TITLE,
    FOLDER_NOT_OPENED_TITLE,
    UserDialogs,
)

FIXED_TIME: Final[datetime] = datetime(2026, 12, 7, 14, 2, 11)
COLUMNS: Final[tuple[str, ...]] = ("href", "src")


class DialogAnswerer(QObject):
    """Answers the column dialog as soon as it is open, as a person would.

    Attributes:
        choice: The column to pick, or ``None`` to press Cancel.
        answered: Whether a dialog was found and answered.
    """

    def __init__(self, parent: QWidget, choice: str | None) -> None:
        """Prepare an answer for the next dialog of a window.

        Args:
            parent: The window the dialog belongs to.
            choice: The column to pick, or ``None`` to press Cancel.
        """
        super().__init__()
        self._parent: Final[QWidget] = parent
        self.choice: str | None = choice
        self.answered: bool = False

    def answer(self) -> None:
        """Pick the prepared column and press its button, or press Cancel, in the open dialog."""
        dialog = self._parent.findChild(QDialog, "downloadColumnDialog")
        choices = self._parent.findChild(QListWidget, "downloadColumnList")
        if not isinstance(dialog, QDialog) or not isinstance(choices, QListWidget):
            return
        if not dialog.isVisible():
            return
        self.answered = True
        if self.choice is None:
            self._button(dialog, "downloadColumnCancel").click()
            return
        found = choices.findItems(self.choice, Qt.MatchFlag.MatchExactly)
        assert len(found) == 1, f"the dialog lists {self.choice} once"
        choices.setCurrentItem(found[0])
        self._button(dialog, "downloadColumnAccept").click()

    @staticmethod
    def _button(dialog: QDialog, name: str) -> QPushButton:
        """The dialog's push button with this object name."""
        button = dialog.findChild(QPushButton, name)
        assert isinstance(button, QPushButton), f"no button named {name}"
        return button


class MessageRecordingDialogs(UserDialogs):
    """The real asker, except that message boxes are recorded instead of shown.

    Attributes:
        messages: Every message box asked for, as title and text.
    """

    def __init__(self, parent: QWidget, recipes: RecipeStore, history: HistoryStore) -> None:
        """Create an asker that has shown nothing yet.

        Args:
            parent: The window, passed on to the real class.
            recipes: Passed on to the real class.
            history: Passed on to the real class.
        """
        super().__init__(parent, recipes, history)
        self.messages: list[tuple[str, str]] = []

    def show_message(self, title: str, text: str) -> None:
        """Record the message instead of showing it.

        Args:
            title: The message box's title.
            text: The message.
        """
        self.messages.append((title, text))


@pytest.fixture
def dialogs(qtbot: QtBot, tmp_path: Path) -> UserDialogs:
    """Hand a test an asker for a window of its own.

    Args:
        qtbot: pytest-qt's helper, which owns the window.
        tmp_path: The test's own folder for the stores.

    Returns:
        The asker.
    """
    parent = QWidget()
    qtbot.addWidget(parent)
    recipes = RecipeStore(tmp_path / "recipes", JobCodec())
    return UserDialogs(parent, recipes, HistoryStore(tmp_path / "history.json"))


class TestUserDialogs:
    """Checks what can be checked of the question asker without a person answering."""

    def test_construction_opens_nothing(self, qtbot: QtBot, tmp_path: Path) -> None:
        """Creating the asker shows no dialog and creates no folder or file."""
        parent = QWidget()
        qtbot.addWidget(parent)
        UserDialogs(
            parent,
            RecipeStore(tmp_path / "recipes", JobCodec()),
            HistoryStore(tmp_path / "history.json"),
        )
        assert QApplication.activeModalWidget() is None
        assert list(tmp_path.iterdir()) == []

    @pytest.mark.parametrize("export_format", list(ExportFormat))
    def test_suggested_file_name_has_time_and_extension(self, export_format: ExportFormat) -> None:
        """The suggested name carries the time and the format's own extension."""
        name = UserDialogs._suggested_file_name(export_format, FIXED_TIME)
        assert name == f"scrape-20261207-140211.{export_format.value}"
        assert Path(name).name == name

    @pytest.mark.parametrize("export_format", list(ExportFormat))
    def test_file_filter_shows_only_the_format(self, export_format: ExportFormat) -> None:
        """The dialog's filter matches exactly the format's extension."""
        file_filter = UserDialogs._file_filter(export_format)
        assert file_filter.endswith(f"(*.{export_format.value})")
        assert file_filter.count("*.") == 1

    def test_missing_extension_is_added(self, tmp_path: Path) -> None:
        """A name typed without the extension gets it; a different one is kept and added to."""
        plain = UserDialogs._with_extension(tmp_path / "books", ExportFormat.XLSX)
        dotted = UserDialogs._with_extension(tmp_path / "books.v2", ExportFormat.CSV)
        assert plain == tmp_path / "books.xlsx"
        assert dotted == tmp_path / "books.v2.csv"

    def test_present_extension_is_kept(self, tmp_path: Path) -> None:
        """A name that already ends with the extension, in any case, is left alone."""
        lower = UserDialogs._with_extension(tmp_path / "books.json", ExportFormat.JSON)
        upper = UserDialogs._with_extension(tmp_path / "BOOKS.SQLITE", ExportFormat.SQLITE)
        assert lower == tmp_path / "books.json"
        assert upper == tmp_path / "BOOKS.SQLITE"


class TestDownloadColumnDialog:
    """Checks the small list dialog that asks which column's files to save."""

    def test_dialog_lists_the_columns_under_its_title(self, dialogs: UserDialogs) -> None:
        """The dialog is titled "Save files", lists every column and selects the first."""
        dialog, choices = dialogs._column_dialog(COLUMNS)
        assert dialog.windowTitle() == DOWNLOAD_COLUMN_TITLE == "Save files"
        assert [choices.item(row).text() for row in range(choices.count())] == list(COLUMNS)
        current = choices.currentItem()
        assert current is not None and current.text() == COLUMNS[0]
        assert dialog.isModal()
        assert not dialog.isVisible()
        accept = dialog.findChild(QPushButton, "downloadColumnAccept")
        assert isinstance(accept, QPushButton)
        assert accept.isDefault()
        assert accept.property("role") == "primary"
        dialog.deleteLater()

    def test_no_columns_are_refused(self, dialogs: UserDialogs) -> None:
        """There must be something to choose from."""
        with pytest.raises(ValueError, match="no column"):
            dialogs.choose_download_column(())

    @pytest.mark.parametrize("choice", list(COLUMNS))
    def test_chosen_column_is_returned(self, dialogs: UserDialogs, choice: str) -> None:
        """The column the user picks and accepts comes back."""
        answerer = self._answer_soon(dialogs, choice)
        assert dialogs.choose_download_column(COLUMNS) == choice
        assert answerer.answered

    def test_cancel_returns_none(self, dialogs: UserDialogs) -> None:
        """Cancelling the dialog chooses nothing."""
        answerer = self._answer_soon(dialogs, None)
        assert dialogs.choose_download_column(COLUMNS) is None
        assert answerer.answered

    @staticmethod
    def _answer_soon(dialogs: UserDialogs, choice: str | None) -> DialogAnswerer:
        """Have the dialog the asker opens next answered from the event loop it runs."""
        answerer = DialogAnswerer(dialogs._parent, choice)
        QTimer.singleShot(0, answerer.answer)
        return answerer


class TestOpenFolder:
    """Checks ``open_folder`` on the one path that never reaches the file manager."""

    def test_a_file_in_place_of_the_folder_is_told(self, qtbot: QtBot, tmp_path: Path) -> None:
        """A folder that cannot be made is told in a message box; nothing is opened."""
        parent = QWidget()
        qtbot.addWidget(parent)
        recipes = RecipeStore(tmp_path / "recipes", JobCodec())
        asker = MessageRecordingDialogs(parent, recipes, HistoryStore(tmp_path / "history.json"))
        blocker = tmp_path / "work"
        blocker.write_text("not a folder", encoding="utf-8")
        asker.open_folder(blocker)
        assert len(asker.messages) == 1
        title, text = asker.messages[0]
        assert title == FOLDER_NOT_OPENED_TITLE
        assert str(blocker) in text
