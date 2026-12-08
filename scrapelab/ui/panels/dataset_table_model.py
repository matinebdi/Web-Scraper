import ntpath
from typing import Final

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QObject, QPersistentModelIndex, Qt

from scrapelab.core.models import Dataset
from scrapelab.ui.panels.thumbnail_cache import ThumbnailCache

ModelIndex = QModelIndex | QPersistentModelIndex
ROOT_INDEX: Final[QModelIndex] = QModelIndex()
DISPLAY_ROLE: Final[int] = int(Qt.ItemDataRole.DisplayRole)
TOOLTIP_ROLE: Final[int] = int(Qt.ItemDataRole.ToolTipRole)
DECORATION_ROLE: Final[int] = int(Qt.ItemDataRole.DecorationRole)
ALIGNMENT_ROLE: Final[int] = int(Qt.ItemDataRole.TextAlignmentRole)
TEXT_ROLES: Final[frozenset[int]] = frozenset({DISPLAY_ROLE, TOOLTIP_ROLE})
CELL_ROLES: Final[frozenset[int]] = frozenset({DISPLAY_ROLE, TOOLTIP_ROLE, DECORATION_ROLE})
HEADER_ALIGNMENT: Final[int] = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)


class DatasetTableModel(QAbstractTableModel):
    """Presents one dataset to a Qt table view, read-only.

    Before the first dataset the model is empty: no rows and no columns. Cells answer
    the display role and the tooltip role (the same text, so a cut-off cell can be read
    in full); every other role, and every index outside the table, answers ``None``.

    A cell whose text has the form of a saved picture's path
    (``ThumbnailCache.may_be_picture``) is shown as that picture: the decoration role
    gives the small picture from the cache (``None`` when the file cannot be read as
    one), the display role the file's name, and the tooltip role the whole path. Which
    columns can hold such cells is decided once per dataset, in ``set_dataset``, so the
    disk is never touched for a cell of any other column. The dataset itself is never
    changed, so an export keeps the full path.
    """

    def __init__(self, thumbnails: ThumbnailCache, parent: QObject | None = None) -> None:
        """Create an empty model.

        Args:
            thumbnails: Makes and keeps the small pictures of saved picture files; it may
                be shared with other models.
            parent: Qt parent that owns the model, or ``None``.
        """
        super().__init__(parent)
        self._thumbnails: Final[ThumbnailCache] = thumbnails
        self._columns: tuple[str, ...] = ()
        self._rows: tuple[tuple[str, ...], ...] = ()
        self._picture_columns: tuple[int, ...] = ()

    def set_dataset(self, dataset: Dataset) -> None:
        """Replace what the table shows, and find the columns that hold saved pictures.

        Args:
            dataset: The dataset to show; its rows already match its columns.
        """
        self.beginResetModel()
        self._columns = dataset.columns
        self._rows = dataset.rows
        self._picture_columns = tuple(
            column
            for column in range(len(dataset.columns))
            if any(self._thumbnails.may_be_picture(row[column]) for row in dataset.rows)
        )
        self.endResetModel()

    def picture_columns(self) -> tuple[int, ...]:
        """Give the columns that are shown as pictures, so the view can give them room.

        Returns:
            The positions, in the dataset's order, of the columns in which at least one
            cell has the form of a saved picture's path; empty when there is none.
        """
        return self._picture_columns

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
        """Give the text, or the small picture, of one cell.

        Args:
            index: Which cell.
            role: What Qt wants to know about the cell.

        Returns:
            For a cell holding a saved picture's path: the small picture (or ``None``)
            for the decoration role, the file's name for the display role and the path
            for the tooltip role. For any other cell: its text for the display and
            tooltip roles. ``None`` for other roles and for an invalid or out-of-range
            index.
        """
        if role not in CELL_ROLES or not index.isValid():
            return None
        row, column = index.row(), index.column()
        if not (0 <= row < len(self._rows) and 0 <= column < len(self._columns)):
            return None
        text = self._rows[row][column]
        if column in self._picture_columns and self._thumbnails.may_be_picture(text):
            return self._picture_data(text, role)
        return text if role in TEXT_ROLES else None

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

    def _picture_data(self, path_text: str, role: int) -> object:
        """The small picture, the file's name or the whole path of a saved picture's cell."""
        if role == DECORATION_ROLE:
            return self._thumbnails.pixmap_for(path_text)
        if role == DISPLAY_ROLE:
            # Both separators count, whatever the system: the path was written on this one.
            return ntpath.basename(path_text)
        return path_text
