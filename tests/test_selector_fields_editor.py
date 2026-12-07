from typing import Final

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QTableWidget
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from scrapelab.core.limits import MAX_FIELDS
from scrapelab.core.models import FieldSpec
from scrapelab.ui.panels.selector_fields_editor import SelectorFieldsEditor

BOOK_FIELDS: Final[tuple[FieldSpec, ...]] = (
    FieldSpec("title", "h3 a", "title"),
    FieldSpec("price", "p.price_color", ""),
    FieldSpec("rating", "p.star-rating", "class"),
)
LEFT: Final[Qt.MouseButton] = Qt.MouseButton.LeftButton


@pytest.fixture
def editor(qtbot: QtBot) -> SelectorFieldsEditor:
    """Hand a test a fields editor that is closed after the test.

    Args:
        qtbot: pytest-qt's helper, which owns the widget.

    Returns:
        A new editor with no rows.
    """
    widget = SelectorFieldsEditor()
    qtbot.addWidget(widget)
    return widget


class TestSelectorFieldsEditor:
    """Checks how fields are edited, read back and limited."""

    def test_new_editor_has_no_fields(self, editor: SelectorFieldsEditor) -> None:
        """An editor starts empty, with Remove disabled."""
        assert editor.fields() == ()
        assert not self._button(editor, "removeFieldButton").isEnabled()

    def test_set_fields_round_trips(self, editor: SelectorFieldsEditor) -> None:
        """Fields set from code come back unchanged and in order."""
        editor.set_fields(BOOK_FIELDS)
        assert editor.fields() == BOOK_FIELDS

    def test_set_fields_replaces_the_rows(self, editor: SelectorFieldsEditor) -> None:
        """Setting fields again does not keep the earlier rows."""
        editor.set_fields(BOOK_FIELDS)
        editor.set_fields(BOOK_FIELDS[:1])
        assert editor.fields() == BOOK_FIELDS[:1]
        assert self._table(editor).rowCount() == 1

    def test_incomplete_rows_are_skipped_and_text_is_trimmed(self, editor: SelectorFieldsEditor) -> None:
        """Only rows with both a name and a selector count, trimmed of spaces."""
        add = self._button(editor, "addFieldButton")
        for _ in range(3):
            QTest.mouseClick(add, LEFT)
        self._type(editor, 0, ("  title ", " h3 a ", " href "))
        self._type(editor, 1, ("price", "   ", ""))
        self._type(editor, 2, ("", "p.star-rating", ""))
        assert editor.fields() == (FieldSpec("title", "h3 a", "href"),)

    def test_add_stops_at_the_field_limit(self, editor: SelectorFieldsEditor) -> None:
        """Add creates at most ``MAX_FIELDS`` rows and is then disabled."""
        add = self._button(editor, "addFieldButton")
        for _ in range(MAX_FIELDS + 2):
            add.click()
        assert self._table(editor).rowCount() == MAX_FIELDS
        assert not add.isEnabled()
        QTest.mouseClick(self._button(editor, "removeFieldButton"), LEFT)
        assert add.isEnabled()

    def test_set_fields_refuses_too_many_fields(self, editor: SelectorFieldsEditor) -> None:
        """More than ``MAX_FIELDS`` fields are refused and the rows stay as they were."""
        editor.set_fields(BOOK_FIELDS)
        too_many = tuple(FieldSpec(f"f{n}", "p", "") for n in range(MAX_FIELDS + 1))
        with pytest.raises(ValueError, match=str(MAX_FIELDS)):
            editor.set_fields(too_many)
        assert editor.fields() == BOOK_FIELDS

    def test_fields_up_to_the_limit_are_accepted(self, editor: SelectorFieldsEditor) -> None:
        """Exactly ``MAX_FIELDS`` fields fit, and Add is then disabled."""
        full = tuple(FieldSpec(f"f{n}", "p", "") for n in range(MAX_FIELDS))
        editor.set_fields(full)
        assert editor.fields() == full
        assert not self._button(editor, "addFieldButton").isEnabled()

    def test_remove_deletes_the_selected_row(self, editor: SelectorFieldsEditor) -> None:
        """Remove deletes the row the user selected."""
        editor.set_fields(BOOK_FIELDS)
        self._table(editor).setCurrentCell(1, 0)
        QTest.mouseClick(self._button(editor, "removeFieldButton"), LEFT)
        assert editor.fields() == (BOOK_FIELDS[0], BOOK_FIELDS[2])

    def test_remove_without_selection_deletes_the_last_row(self, editor: SelectorFieldsEditor) -> None:
        """With no row selected, Remove deletes the bottom row; at zero rows it is disabled."""
        editor.set_fields(BOOK_FIELDS[:1])
        remove = self._button(editor, "removeFieldButton")
        QTest.mouseClick(remove, LEFT)
        assert editor.fields() == ()
        assert not remove.isEnabled()

    @staticmethod
    def _table(editor: SelectorFieldsEditor) -> QTableWidget:
        """The editor's table of rows."""
        table = editor.findChild(QTableWidget, "fieldsTable")
        assert table is not None
        return table

    @staticmethod
    def _button(editor: SelectorFieldsEditor, name: str) -> QPushButton:
        """One of the editor's buttons, by object name."""
        button = editor.findChild(QPushButton, name)
        assert button is not None
        return button

    def _type(self, editor: SelectorFieldsEditor, row: int, texts: tuple[str, str, str]) -> None:
        """Put the given name, selector and attribute into one row, as if typed."""
        table = self._table(editor)
        for column, text in enumerate(texts):
            item = table.item(row, column)
            assert item is not None
            item.setText(text)
