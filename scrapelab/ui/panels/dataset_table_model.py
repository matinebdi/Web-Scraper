from typing import Final

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QObject, QPersistentModelIndex, Qt

from scrapelab.core.models import Dataset

ModelIndex = QModelIndex | QPersistentModelIndex
ROOT_INDEX: Final[QModelIndex] = QModelIndex()
DISPLAY_ROLE: Final[int] = int(Qt.ItemDataRole.DisplayRole)
TOOLTIP_ROLE: Final[int] = int(Qt.ItemDataRole.ToolTipRole)
ALIGNMENT_ROLE: Final[int] = int(Qt.ItemDataRole.TextAlignmentRole)
TEXT_ROLES: Final[frozenset[int]] = frozenset({DISPLAY_ROLE, TOOLTIP_ROLE})
HEADER_ALIGNMENT: Final[int] = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)


class DatasetTableModel(QAbstractTableModel):
    """Presents one dataset to a Qt table view, read-only.

    Before the first dataset the model is empty: no rows and no columns. Cells answer
    the display role and the tooltip role (the same text, so a cut-off cell can be read
    in full); every other role, and every index outside the table, answers ``None``.
    """

    def __init__(self, parent: QObject | None = None) -> None:
        """Create an empty model.

        Args:
            parent: Qt parent that owns the model, or ``None``.
        """
        super().__init__(parent)
        self._columns: tuple[str, ...] = ()
        self._rows: tuple[tuple[str, ...], ...] = ()

    def set_dataset(self, dataset: Dataset) -> None:
        """Replace what the table shows.

        Args:
            dataset: The dataset to show; its rows already match its columns.
        """
        self.beginResetModel()
        self._columns = dataset.columns
        self._rows = dataset.rows
        self.endResetModel()

    def rowCount(self, parent: ModelIndex = ROOT_INDEX) -> int:  # noqa: N802 - Qt virtual override
        """Count the rows of the table.

        Args:
            parent: Must be the invalid root index; the table is flat.

        Returns:
            Number of rows, or 0 for any valid parent.
        """
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: ModelIndex = ROOT_INDEX) -> int:  # noqa: N802 - Qt virtual override
        """Count the columns of the table.

        Args:
            parent: Must be the invalid root index; the table is flat.

        Returns:
            Number of columns, or 0 for any valid parent.
        """
        return 0 if parent.isValid() else len(self._columns)

    def data(self, index: ModelIndex, role: int = DISPLAY_ROLE) -> object:
        """Give the text of one cell.

        Args:
            index: Which cell.
            role: What Qt wants to know about the cell.

        Returns:
            The cell text for the display and tooltip roles; ``None`` for other roles
            and for an invalid or out-of-range index.
        """
        if not index.isValid() or role not in TEXT_ROLES:
            return None
        row, column = index.row(), index.column()
        if not (0 <= row < len(self._rows) and 0 <= column < len(self._columns)):
            return None
        return self._rows[row][column]

    def headerData(  # noqa: N802 - Qt virtual override
        self, section: int, orientation: Qt.Orientation, role: int = DISPLAY_ROLE
    ) -> object:
        """Give a column name or a row number.

        Args:
            section: Column or row position, starting at 0.
            orientation: Horizontal for column names, vertical for row numbers.
            role: What Qt wants to know about the header.

        Returns:
            The column name, or the row number counted from 1, for the display role;
            left alignment for column names under the alignment role; ``None`` for other
            roles and for a section outside the table.
        """
        if role == ALIGNMENT_ROLE and orientation == Qt.Orientation.Horizontal:
            return HEADER_ALIGNMENT
        if role != DISPLAY_ROLE:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self._columns[section] if 0 <= section < len(self._columns) else None
        return str(section + 1) if 0 <= section < len(self._rows) else None
