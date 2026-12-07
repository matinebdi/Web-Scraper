from typing import Final

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from scrapelab.core.limits import MAX_FIELDS
from scrapelab.core.models import FieldSpec

HEADERS: Final[tuple[str, ...]] = ("Name", "CSS selector", "Attribute")
HEADER_TIPS: Final[tuple[str, ...]] = (
    "Column name in the results",
    "CSS selector evaluated inside each item",
    "HTML attribute to read, such as href; leave empty for the element's text",
)
NAME_COLUMN: Final[int] = 0
SELECTOR_COLUMN: Final[int] = 1
ATTRIBUTE_COLUMN: Final[int] = 2
MONO_COLUMNS: Final[frozenset[int]] = frozenset({SELECTOR_COLUMN, ATTRIBUTE_COLUMN})
NAME_COLUMN_WIDTH: Final[int] = 110
ATTRIBUTE_COLUMN_WIDTH: Final[int] = 90
MIN_TABLE_HEIGHT: Final[int] = 132
ADD_TEXT: Final[str] = "Add field"
REMOVE_TEXT: Final[str] = "Remove field"
LIMIT_TIP: Final[str] = f"At most {MAX_FIELDS} fields"
SPACING: Final[int] = 6
BUTTON_SPACING: Final[int] = 8


class SelectorFieldsEditor(QWidget):
    """Lets the user edit the list of field names, selectors and attributes.

    The rows live in a small editable table with Add and Remove buttons. The table never
    holds more than ``MAX_FIELDS`` rows: Add is disabled at the limit. Rows the user left
    without a name or a selector are kept on screen but not returned by ``fields()``.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build an editor with no rows.

        Args:
            parent: Qt parent widget, or ``None``.
        """
        super().__init__(parent)
        self.setObjectName("selectorFieldsEditor")
        self._table: Final[QTableWidget] = QTableWidget(0, len(HEADERS), self)
        self._add_button: Final[QPushButton] = QPushButton(ADD_TEXT, self)
        self._remove_button: Final[QPushButton] = QPushButton(REMOVE_TEXT, self)
        self._build()
        self._add_button.clicked.connect(self._add_empty_row)
        self._remove_button.clicked.connect(self._remove_current_row)
        self._update_buttons()

    def fields(self) -> tuple[FieldSpec, ...]:
        """Give the rows that have both a name and a selector.

        Returns:
            One field per complete row, top to bottom, with every text trimmed.
        """
        complete: list[FieldSpec] = []
        for row in range(min(self._table.rowCount(), MAX_FIELDS)):
            name = self._cell_text(row, NAME_COLUMN)
            selector = self._cell_text(row, SELECTOR_COLUMN)
            if name and selector:
                attribute = self._cell_text(row, ATTRIBUTE_COLUMN)
                complete.append(FieldSpec(name, selector, attribute))
        return tuple(complete)

    def set_fields(self, fields: tuple[FieldSpec, ...]) -> None:
        """Replace the rows with the given fields.

        Args:
            fields: The fields to show, top to bottom.

        Raises:
            ValueError: If there are more than ``MAX_FIELDS`` fields.
        """
        if len(fields) > MAX_FIELDS:
            raise ValueError(f"at most {MAX_FIELDS} fields are allowed, got {len(fields)}")
        self._table.setRowCount(0)
        for field in fields:
            self._append_row((field.name, field.selector, field.attribute))
        self._update_buttons()

    def _build(self) -> None:
        """Lay out the table above the two buttons."""
        self._table.setObjectName("fieldsTable")
        self._table.setHorizontalHeaderLabels(list(HEADERS))
        for column, tip in enumerate(HEADER_TIPS):
            header_item = self._table.horizontalHeaderItem(column)
            if header_item is not None:
                header_item.setToolTip(tip)
        header = self._table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(NAME_COLUMN, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(SELECTOR_COLUMN, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(ATTRIBUTE_COLUMN, QHeaderView.ResizeMode.Interactive)
        header.resizeSection(NAME_COLUMN, NAME_COLUMN_WIDTH)
        header.resizeSection(ATTRIBUTE_COLUMN, ATTRIBUTE_COLUMN_WIDTH)
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setMinimumHeight(MIN_TABLE_HEIGHT)
        self._add_button.setObjectName("addFieldButton")
        self._remove_button.setObjectName("removeFieldButton")
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(BUTTON_SPACING)
        buttons.addWidget(self._add_button)
        buttons.addWidget(self._remove_button)
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACING)
        layout.addWidget(self._table, 1)
        layout.addLayout(buttons)

    def _append_row(self, texts: tuple[str, str, str]) -> None:
        """Add one row at the bottom holding the given name, selector and attribute."""
        assert self._table.rowCount() < MAX_FIELDS, "the field limit is checked by callers"
        row = self._table.rowCount()
        self._table.insertRow(row)
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        for column, text in enumerate(texts):
            item = QTableWidgetItem(text)
            if column in MONO_COLUMNS:
                item.setFont(mono)
            self._table.setItem(row, column, item)

    def _add_empty_row(self) -> None:
        """Add a blank row and select it, unless the field limit is reached."""
        if self._table.rowCount() >= MAX_FIELDS:
            return
        self._append_row(("", "", ""))
        row = self._table.rowCount() - 1
        self._table.setCurrentCell(row, NAME_COLUMN)
        name_item = self._table.item(row, NAME_COLUMN)
        if name_item is not None and self._table.isVisible():
            self._table.editItem(name_item)
        self._update_buttons()

    def _remove_current_row(self) -> None:
        """Remove the selected row, or the last row when none is selected."""
        row = self._table.currentRow()
        if row < 0:
            row = self._table.rowCount() - 1
        if row >= 0:
            self._table.removeRow(row)
        self._update_buttons()

    def _update_buttons(self) -> None:
        """Enable Add below the field limit and Remove while there is a row."""
        rows = self._table.rowCount()
        at_limit = rows >= MAX_FIELDS
        self._add_button.setEnabled(not at_limit)
        self._add_button.setToolTip(LIMIT_TIP if at_limit else "")
        self._remove_button.setEnabled(rows > 0)

    def _cell_text(self, row: int, column: int) -> str:
        """Give the trimmed text of one cell; empty when the cell has no item."""
        item = self._table.item(row, column)
        return "" if item is None else item.text().strip()
