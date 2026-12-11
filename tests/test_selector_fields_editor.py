from collections.abc import Iterator
from typing import Final

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontMetrics, QPalette
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton, QTableWidget
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from scrapelab.core.limits import MAX_FIELDS
from scrapelab.core.models import FieldSpec
from scrapelab.ui.app.theme import Theme
from scrapelab.ui.app.theme_manager import MONO_FAMILIES, ThemeManager
from scrapelab.ui.panels.selector_fields_editor import (
    ATTRIBUTE_COLUMN,
    NAME_COLUMN,
    ROW_HEIGHT,
    SELECTOR_COLUMN,
    SelectorFieldsEditor,
)

BOOK_FIELDS: Final[tuple[FieldSpec, ...]] = (
    FieldSpec("title", "h3 a", "title"),
    FieldSpec("price", "p.price_color", ""),
    FieldSpec("rating", "p.star-rating", "class"),
)
LEFT: Final[Qt.MouseButton] = Qt.MouseButton.LeftButton
EDITOR_SIZE: Final[tuple[int, int]] = (360, 240)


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


@pytest.fixture(params=list(Theme))
def themed_app(request: pytest.FixtureRequest, qapp: QApplication) -> Iterator[QApplication]:
    """Apply each theme in turn and restore the application's look after the test.

    Args:
        request: pytest's request, whose ``param`` is the theme to apply.
        qapp: The test session's application.

    Yields:
        The application, with the theme's palette and style sheet.
    """
    style_name = qapp.style().name()
    palette = QPalette(qapp.palette())
    font = QFont(qapp.font())
    ThemeManager(qapp, request.param)
    yield qapp
    qapp.setStyleSheet("")
    qapp.setPalette(palette)
    qapp.setFont(font)
    qapp.setStyle(style_name)


class TestSelectorFieldsEditorLook:
    """Checks the row height and the monospace selector cells, in both themes."""

    def test_rows_are_as_tall_as_a_text_field(
        self, themed_app: QApplication, editor: SelectorFieldsEditor, qtbot: QtBot
    ) -> None:
        """Rows set from code and rows added by the user are all ``ROW_HEIGHT`` tall."""
        editor.set_fields(BOOK_FIELDS)
        self._show(editor, qtbot)
        self._button(editor, "addFieldButton").click()
        table = self._table(editor)
        assert [table.rowHeight(row) for row in range(table.rowCount())] == [ROW_HEIGHT] * (len(BOOK_FIELDS) + 1)

    def test_text_fits_its_row(
        self, themed_app: QApplication, editor: SelectorFieldsEditor, qtbot: QtBot
    ) -> None:
        """The cell text is not clipped: each row is taller than a line of its font."""
        editor.set_fields(BOOK_FIELDS)
        self._show(editor, qtbot)
        table = self._table(editor)
        for column in (NAME_COLUMN, SELECTOR_COLUMN, ATTRIBUTE_COLUMN):
            item = table.item(0, column)
            assert item is not None
            shown = item.font().resolve(table.font())
            assert QFontMetrics(shown).height() < table.rowHeight(0)

    @pytest.mark.parametrize("column", [SELECTOR_COLUMN, ATTRIBUTE_COLUMN])
    def test_selector_cells_are_monospace_at_the_theme_size(
        self, themed_app: QApplication, editor: SelectorFieldsEditor, qtbot: QtBot, column: int
    ) -> None:
        """Selector and attribute cells use the theme's monospace families, not a smaller font."""
        editor.set_fields(BOOK_FIELDS)
        self._show(editor, qtbot)
        table = self._table(editor)
        item = table.item(0, column)
        assert item is not None
        shown = item.font().resolve(table.font())
        assert shown.families() == list(MONO_FAMILIES)
        assert shown.pixelSize() == table.font().pixelSize()

    def test_name_cells_keep_the_table_font(
        self, themed_app: QApplication, editor: SelectorFieldsEditor, qtbot: QtBot
    ) -> None:
        """Field names are shown in the table's own font."""
        editor.set_fields(BOOK_FIELDS)
        self._show(editor, qtbot)
        table = self._table(editor)
        item = table.item(0, NAME_COLUMN)
        assert item is not None
        assert item.font().resolve(table.font()).families() == table.font().families()

    @pytest.mark.parametrize(
        ("column", "role"),
        [(NAME_COLUMN, None), (SELECTOR_COLUMN, "mono"), (ATTRIBUTE_COLUMN, "mono")],
    )
    def test_cell_editor_has_its_role_and_fits_its_row(
        self,
        themed_app: QApplication,
        editor: SelectorFieldsEditor,
        qtbot: QtBot,
        column: int,
        role: str | None,
    ) -> None:
        """The in-place editor of a selector cell takes the mono role and fits its row."""
        editor.set_fields(BOOK_FIELDS)
        self._show(editor, qtbot)
        table = self._table(editor)
        table.setCurrentCell(1, column)
        item = table.item(1, column)
        assert item is not None
        table.editItem(item)
        line_edit = table.findChild(QLineEdit)
        assert isinstance(line_edit, QLineEdit)
        assert line_edit.property("role") == role
        assert line_edit.sizeHint().height() <= table.rowHeight(1)
        assert line_edit.height() <= table.rowHeight(1)

    @staticmethod
    def _show(editor: SelectorFieldsEditor, qtbot: QtBot) -> None:
        """Show the editor so the style sheet has been applied to it and its table."""
        editor.resize(*EDITOR_SIZE)
        editor.show()
        qtbot.waitExposed(editor)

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

    def test_cells_stay_on_one_line_with_the_whole_text_in_the_tooltip(
        self, editor: SelectorFieldsEditor
    ) -> None:
        """Cells are shortened, not wrapped; the tooltip follows the text, also after an edit."""
        table = editor.findChild(QTableWidget, "fieldsTable")
        assert isinstance(table, QTableWidget)
        assert not table.wordWrap()
        editor.set_fields(BOOK_FIELDS)
        cell = table.item(0, 1)
        assert cell is not None
        assert cell.toolTip() == BOOK_FIELDS[0].selector
        cell.setText("div.image_container img")
        assert cell.toolTip() == "div.image_container img"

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
