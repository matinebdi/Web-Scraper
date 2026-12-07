from pathlib import Path
from typing import Final

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel, QLineEdit, QListWidget, QPushButton, QWidget
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from scrapelab.core.models import DatasetKind, ExtractMode, FetchMode, Recipe, ScrapeJob
from scrapelab.core.storage.job_codec import JobCodec
from scrapelab.core.storage.recipe_store import RecipeStore
from scrapelab.ui.dialogs.recipe_dialog import RecipeDialog

LEFT: Final[Qt.MouseButton] = Qt.MouseButton.LeftButton
NO_KEYS: Final[Qt.KeyboardModifier] = Qt.KeyboardModifier.NoModifier
JOB: Final[ScrapeJob] = ScrapeJob(
    start_url="https://books.toscrape.com/",
    fetch_mode=FetchMode.HTTP,
    extract_mode=ExtractMode.AUTO,
    auto_kinds=frozenset({DatasetKind.TABLE}),
    item_selector="",
    fields=(),
    next_page="",
    max_pages=1,
    delay_seconds=2.0,
)
BOOKS: Final[Recipe] = Recipe("books", JOB)
QUOTES: Final[Recipe] = Recipe("quotes", JOB)


@pytest.fixture
def store(tmp_path: Path) -> RecipeStore:
    """Hand a test a recipe store holding "books" and "quotes".

    Args:
        tmp_path: A fresh folder for this test.

    Returns:
        The store, saving into ``tmp_path / "recipes"``.
    """
    recipes = RecipeStore(tmp_path / "recipes", JobCodec())
    recipes.save(BOOKS)
    recipes.save(QUOTES)
    return recipes


class RecipeDialogChecks:
    """Shared helpers of the recipe dialog tests."""

    @staticmethod
    def _open(qtbot: QtBot, store: RecipeStore) -> RecipeDialog:
        """Show a dialog for a store without blocking, closed after the test."""
        dialog = RecipeDialog(store)
        qtbot.addWidget(dialog)
        dialog.open()
        qtbot.waitExposed(dialog)
        return dialog

    @staticmethod
    def _child(dialog: RecipeDialog, kind: type[QWidget], name: str) -> QWidget:
        """One child of the dialog, by type and object name."""
        child = dialog.findChild(kind, name)
        assert child is not None, name
        return child

    def _list(self, dialog: RecipeDialog) -> QListWidget:
        """The dialog's list of names."""
        names = self._child(dialog, QListWidget, "recipeList")
        assert isinstance(names, QListWidget)
        return names

    def _names(self, dialog: RecipeDialog) -> list[str]:
        """The names the list shows, top to bottom, leaving out hidden ones."""
        names = self._list(dialog)
        items = [names.item(row) for row in range(names.count())]
        return [item.text() for item in items if not item.isHidden()]

    def _select(self, dialog: RecipeDialog, name: str) -> None:
        """Select one name in the list."""
        names = self._list(dialog)
        matches = names.findItems(name, Qt.MatchFlag.MatchExactly)
        assert len(matches) == 1
        names.setCurrentItem(matches[0])

    def _message(self, dialog: RecipeDialog) -> QLabel:
        """The message label below the list."""
        message = self._child(dialog, QLabel, "recipeMessage")
        assert isinstance(message, QLabel)
        return message


class TestRecipeDialogOpen(RecipeDialogChecks):
    """Checks listing, opening and cancelling."""

    def test_lists_the_saved_names(self, qtbot: QtBot, store: RecipeStore) -> None:
        """Every saved recipe is listed, sorted, and Open waits for a selection."""
        dialog = self._open(qtbot, store)
        assert self._names(dialog) == ["books", "quotes"]
        assert not self._child(dialog, QPushButton, "openButton").isEnabled()

    def test_open_button_loads_and_accepts(self, qtbot: QtBot, store: RecipeStore) -> None:
        """Open loads the selected recipe and accepts the dialog."""
        dialog = self._open(qtbot, store)
        self._select(dialog, "quotes")
        with qtbot.waitSignal(dialog.accepted):
            QTest.mouseClick(self._child(dialog, QPushButton, "openButton"), LEFT)
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.chosen() == QUOTES

    def test_double_click_opens(self, qtbot: QtBot, store: RecipeStore) -> None:
        """Double-clicking a name opens it."""
        dialog = self._open(qtbot, store)
        names = self._list(dialog)
        item = names.item(0)
        centre = names.visualItemRect(item).center()
        with qtbot.waitSignal(dialog.accepted):
            QTest.mouseClick(names.viewport(), LEFT, NO_KEYS, centre)
            QTest.mouseDClick(names.viewport(), LEFT, NO_KEYS, centre)
        assert dialog.chosen() == BOOKS

    def test_cancel_chooses_nothing(self, qtbot: QtBot, store: RecipeStore) -> None:
        """Cancel rejects the dialog and ``chosen`` gives ``None``."""
        dialog = self._open(qtbot, store)
        self._select(dialog, "books")
        with qtbot.waitSignal(dialog.rejected):
            QTest.mouseClick(self._child(dialog, QPushButton, "cancelButton"), LEFT)
        assert dialog.chosen() is None

    def test_filter_hides_other_names(self, qtbot: QtBot, store: RecipeStore) -> None:
        """Typing in the filter keeps only the names that contain the text."""
        dialog = self._open(qtbot, store)
        filter_field = self._child(dialog, QLineEdit, "recipeFilter")
        assert isinstance(filter_field, QLineEdit)
        QTest.keyClicks(filter_field, "QUO")
        assert self._names(dialog) == ["quotes"]

    def test_damaged_file_is_reported_in_the_dialog(
        self, qtbot: QtBot, store: RecipeStore, tmp_path: Path
    ) -> None:
        """A recipe that is not valid JSON gives a red message and the dialog stays open."""
        (tmp_path / "recipes" / "broken.json").write_text("{not json", encoding="utf-8")
        dialog = self._open(qtbot, store)
        self._select(dialog, "broken")
        QTest.mouseClick(self._child(dialog, QPushButton, "openButton"), LEFT)
        message = self._message(dialog)
        assert message.isVisible()
        assert message.property("tone") == "bad"
        assert "“broken” could not be opened" in message.text()
        assert dialog.isVisible()
        assert dialog.chosen() is None

    def test_missing_file_is_reported_in_the_dialog(
        self, qtbot: QtBot, store: RecipeStore, tmp_path: Path
    ) -> None:
        """A recipe whose file vanished after listing gives a red message, not an exception."""
        dialog = self._open(qtbot, store)
        (tmp_path / "recipes" / "books.json").unlink()
        self._select(dialog, "books")
        QTest.mouseClick(self._child(dialog, QPushButton, "openButton"), LEFT)
        assert self._message(dialog).property("tone") == "bad"
        assert dialog.chosen() is None

    def test_empty_folder_shows_a_friendly_hint(self, qtbot: QtBot, tmp_path: Path) -> None:
        """With no saved recipe the dialog says how to make one."""
        dialog = self._open(qtbot, RecipeStore(tmp_path / "none", JobCodec()))
        empty = self._child(dialog, QLabel, "recipeEmpty")
        assert isinstance(empty, QLabel)
        assert empty.isVisible()
        assert "No saved recipes yet" in empty.text()
        assert not self._list(dialog).isVisible()


class TestRecipeDialogDelete(RecipeDialogChecks):
    """Checks the in-dialog confirmation before a recipe is deleted."""

    def test_first_press_asks_for_confirmation(self, qtbot: QtBot, store: RecipeStore) -> None:
        """One press of Delete changes the button and deletes nothing."""
        dialog = self._open(qtbot, store)
        self._select(dialog, "books")
        delete = self._child(dialog, QPushButton, "deleteButton")
        assert isinstance(delete, QPushButton)
        QTest.mouseClick(delete, LEFT)
        assert delete.text() == "Confirm delete"
        assert store.names() == ("books", "quotes")

    def test_second_press_deletes(self, qtbot: QtBot, store: RecipeStore) -> None:
        """Confirm delete removes the recipe from the store and the list."""
        dialog = self._open(qtbot, store)
        self._select(dialog, "books")
        delete = self._child(dialog, QPushButton, "deleteButton")
        assert isinstance(delete, QPushButton)
        QTest.mouseClick(delete, LEFT)
        QTest.mouseClick(delete, LEFT)
        assert store.names() == ("quotes",)
        assert self._names(dialog) == ["quotes"]
        assert delete.text() == "Delete"
        assert "was deleted" in self._message(dialog).text()

    def test_other_selection_cancels_the_confirmation(self, qtbot: QtBot, store: RecipeStore) -> None:
        """Selecting another name turns Confirm delete back into Delete."""
        dialog = self._open(qtbot, store)
        self._select(dialog, "books")
        delete = self._child(dialog, QPushButton, "deleteButton")
        assert isinstance(delete, QPushButton)
        QTest.mouseClick(delete, LEFT)
        self._select(dialog, "quotes")
        assert delete.text() == "Delete"
        QTest.mouseClick(delete, LEFT)
        assert store.names() == ("books", "quotes")
