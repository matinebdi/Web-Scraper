from typing import Final

from PySide6.QtCore import QModelIndex, Qt
from pytestqt.qtbot import QtBot

from scrapelab.core.models import Dataset, DatasetKind
from scrapelab.ui.panels.dataset_table_model import DatasetTableModel

PAGE: Final[str] = "https://books.example.com/page-1.html"
BOOKS: Final[Dataset] = Dataset(
    "Records",
    DatasetKind.RECORDS,
    ("page_url", "title", "price"),
    (
        (PAGE, "A Light in the Attic", "51.77"),
        (PAGE, "Tipping the Velvet", "53.74"),
        (PAGE, "Soumission", "50.10"),
    ),
)
ONE_ROW: Final[Dataset] = Dataset("Links", DatasetKind.LINKS, ("page_url",), ((PAGE,),))
HORIZONTAL: Final[Qt.Orientation] = Qt.Orientation.Horizontal
VERTICAL: Final[Qt.Orientation] = Qt.Orientation.Vertical
DECORATION_ROLE: Final[int] = int(Qt.ItemDataRole.DecorationRole)
TOOLTIP_ROLE: Final[int] = int(Qt.ItemDataRole.ToolTipRole)
ALIGNMENT_ROLE: Final[int] = int(Qt.ItemDataRole.TextAlignmentRole)


class TestDatasetTableModel:
    """Checks how a dataset is presented to a table view."""

    def test_new_model_is_empty(self) -> None:
        """Before the first dataset there are no rows, columns, cells or headers."""
        model = DatasetTableModel()
        assert model.rowCount() == 0
        assert model.columnCount() == 0
        assert model.data(model.index(0, 0)) is None
        assert model.headerData(0, HORIZONTAL) is None
        assert model.headerData(0, VERTICAL) is None

    def test_shape_and_cells_follow_the_dataset(self) -> None:
        """Rows and columns match the dataset, and each cell holds its text."""
        model = DatasetTableModel()
        model.set_dataset(BOOKS)
        assert model.rowCount() == 3
        assert model.columnCount() == 3
        assert model.data(model.index(0, 0)) == PAGE
        assert model.data(model.index(1, 1)) == "Tipping the Velvet"
        assert model.data(model.index(2, 2)) == "50.10"

    def test_headers_are_column_names_and_one_based_row_numbers(self) -> None:
        """Column headers are the dataset's names; row headers count from 1."""
        model = DatasetTableModel()
        model.set_dataset(BOOKS)
        assert [model.headerData(c, HORIZONTAL) for c in range(3)] == list(BOOKS.columns)
        assert [model.headerData(r, VERTICAL) for r in range(3)] == ["1", "2", "3"]
        assert model.headerData(3, HORIZONTAL) is None
        assert model.headerData(3, VERTICAL) is None
        assert model.headerData(-1, VERTICAL) is None

    def test_column_headers_are_left_aligned(self) -> None:
        """Column names line up with the left edge of their cells."""
        model = DatasetTableModel()
        model.set_dataset(BOOKS)
        alignment = model.headerData(0, HORIZONTAL, ALIGNMENT_ROLE)
        assert alignment == int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        assert model.headerData(0, VERTICAL, ALIGNMENT_ROLE) is None

    def test_invalid_and_out_of_range_indexes_give_none(self) -> None:
        """An invalid index, or one left over from a bigger dataset, has no data."""
        model = DatasetTableModel()
        model.set_dataset(BOOKS)
        stale = model.index(2, 2)
        model.set_dataset(ONE_ROW)
        assert model.data(QModelIndex()) is None
        assert model.data(model.index(5, 0)) is None
        assert model.data(stale) is None

    def test_only_text_roles_are_answered(self) -> None:
        """The tooltip repeats the cell text; other roles have no data."""
        model = DatasetTableModel()
        model.set_dataset(BOOKS)
        cell = model.index(0, 1)
        assert model.data(cell, TOOLTIP_ROLE) == "A Light in the Attic"
        assert model.data(cell, DECORATION_ROLE) is None

    def test_table_is_flat(self) -> None:
        """A valid parent has no children."""
        model = DatasetTableModel()
        model.set_dataset(BOOKS)
        parent = model.index(0, 0)
        assert model.rowCount(parent) == 0
        assert model.columnCount(parent) == 0

    def test_set_dataset_resets_the_model(self, qtbot: QtBot) -> None:
        """Views are told to reload everything when the dataset is replaced."""
        model = DatasetTableModel()
        model.set_dataset(BOOKS)
        with qtbot.waitSignals([model.modelAboutToBeReset, model.modelReset]):
            model.set_dataset(ONE_ROW)
        assert model.rowCount() == 1
        assert model.columnCount() == 1
