from pathlib import Path
from typing import Final

import pytest
from PySide6.QtCore import QModelIndex, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPixmap
from pytestqt.qtbot import QtBot

from scrapelab.core.models import Dataset, DatasetKind
from scrapelab.ui.panels.dataset_table_model import MAX_PICTURE_SAMPLE_CELLS, DatasetTableModel
from scrapelab.ui.panels.thumbnail_cache import THUMBNAIL_HEIGHT, ThumbnailCache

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
DISPLAY_ROLE: Final[int] = int(Qt.ItemDataRole.DisplayRole)
PICTURE_SIZE: Final[QSize] = QSize(90, 60)
SRC: Final[str] = "https://books.example.com/cover.png"
WIDE_ROWS: Final[int] = 500
WIDE_COLUMNS: Final[int] = 20


class CountingCache(ThumbnailCache):
    """A real cache that counts how often a picture, or the form of one, is asked for.

    Attributes:
        asked: Every text ``pixmap_for`` was given, in order.
        checked: Every text ``may_be_picture`` was given, in order.
    """

    def __init__(self, root: Path) -> None:
        """Create an empty counting cache.

        Args:
            root: The downloads folder.
        """
        super().__init__(root)
        self.asked: list[str] = []
        self.checked: list[str] = []

    def may_be_picture(self, path_text: str) -> bool:
        """Note the text, then answer as the real cache does.

        Args:
            path_text: The text of a cell.

        Returns:
            The real cache's answer.
        """
        self.checked.append(path_text)
        return super().may_be_picture(path_text)

    def pixmap_for(self, path_text: str) -> QPixmap | None:
        """Note the text, then answer as the real cache does.

        Args:
            path_text: The text of a cell.

        Returns:
            The real cache's answer.
        """
        self.asked.append(path_text)
        return super().pixmap_for(path_text)


@pytest.fixture
def thumbnails(tmp_path: Path, qtbot: QtBot) -> CountingCache:
    """Hand a test a counting cache for a downloads folder in its own folder.

    Args:
        tmp_path: The test's own folder.
        qtbot: pytest-qt's helper; asking for it makes sure the application exists.

    Returns:
        The cache, whose folder exists.
    """
    root = tmp_path / "downloads"
    root.mkdir()
    return CountingCache(root)


@pytest.fixture
def model(thumbnails: CountingCache) -> DatasetTableModel:
    """Hand a test an empty model that uses the counting cache.

    Args:
        thumbnails: The cache the model takes pictures from.

    Returns:
        The model.
    """
    return DatasetTableModel(thumbnails)


class TestDatasetTableModel:
    """Checks how a dataset is presented to a table view."""

    def test_new_model_is_empty(self, model: DatasetTableModel) -> None:
        """Before the first dataset there are no rows, columns, cells or headers."""
        assert model.rowCount() == 0
        assert model.columnCount() == 0
        assert model.data(model.index(0, 0)) is None
        assert model.headerData(0, HORIZONTAL) is None
        assert model.headerData(0, VERTICAL) is None
        assert model.picture_columns() == ()

    def test_shape_and_cells_follow_the_dataset(self, model: DatasetTableModel) -> None:
        """Rows and columns match the dataset, and each cell holds its text."""
        model.set_dataset(BOOKS)
        assert model.rowCount() == 3
        assert model.columnCount() == 3
        assert model.data(model.index(0, 0)) == PAGE
        assert model.data(model.index(1, 1)) == "Tipping the Velvet"
        assert model.data(model.index(2, 2)) == "50.10"

    def test_headers_are_column_names_and_one_based_row_numbers(self, model: DatasetTableModel) -> None:
        """Column headers are the dataset's names; row headers count from 1."""
        model.set_dataset(BOOKS)
        assert [model.headerData(c, HORIZONTAL) for c in range(3)] == list(BOOKS.columns)
        assert [model.headerData(r, VERTICAL) for r in range(3)] == ["1", "2", "3"]
        assert model.headerData(3, HORIZONTAL) is None
        assert model.headerData(3, VERTICAL) is None
        assert model.headerData(-1, VERTICAL) is None

    def test_column_headers_are_left_aligned(self, model: DatasetTableModel) -> None:
        """Column names line up with the left edge of their cells."""
        model.set_dataset(BOOKS)
        alignment = model.headerData(0, HORIZONTAL, ALIGNMENT_ROLE)
        assert alignment == int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        assert model.headerData(0, VERTICAL, ALIGNMENT_ROLE) is None

    def test_invalid_and_out_of_range_indexes_give_none(self, model: DatasetTableModel) -> None:
        """An invalid index, or one left over from a bigger dataset, has no data."""
        model.set_dataset(BOOKS)
        stale = model.index(2, 2)
        model.set_dataset(ONE_ROW)
        assert model.data(QModelIndex()) is None
        assert model.data(model.index(5, 0)) is None
        assert model.data(stale) is None

    def test_only_text_roles_are_answered(self, model: DatasetTableModel) -> None:
        """The tooltip repeats the cell text; other roles have no data."""
        model.set_dataset(BOOKS)
        cell = model.index(0, 1)
        assert model.data(cell, TOOLTIP_ROLE) == "A Light in the Attic"
        assert model.data(cell, DECORATION_ROLE) is None

    def test_table_is_flat(self, model: DatasetTableModel) -> None:
        """A valid parent has no children."""
        model.set_dataset(BOOKS)
        parent = model.index(0, 0)
        assert model.rowCount(parent) == 0
        assert model.columnCount(parent) == 0

    def test_set_dataset_resets_the_model(self, model: DatasetTableModel, qtbot: QtBot) -> None:
        """Views are told to reload everything when the dataset is replaced."""
        model.set_dataset(BOOKS)
        with qtbot.waitSignals([model.modelAboutToBeReset, model.modelReset]):
            model.set_dataset(ONE_ROW)
        assert model.rowCount() == 1
        assert model.columnCount() == 1


class TestDatasetTableModelPictures:
    """Checks how cells holding saved pictures are shown, and that the dataset is kept."""

    @staticmethod
    def _saved(thumbnails: CountingCache, tmp_path: Path) -> tuple[Dataset, str]:
        """An Images dataset whose first row has a saved picture and whose second has none."""
        path = tmp_path / "downloads" / "Images_1" / "cover.png"
        path.parent.mkdir(parents=True)
        image = QImage(PICTURE_SIZE, QImage.Format.Format_RGB32)
        image.fill(QColor("#336699"))
        assert image.save(str(path))
        dataset = Dataset(
            "Images",
            DatasetKind.IMAGES,
            ("page_url", "src", "alt", "file"),
            ((PAGE, SRC, "Cover", str(path)), (PAGE, SRC, "Missing", "")),
        )
        return dataset, str(path)

    def test_saved_picture_is_shown_small_with_its_name(
        self, model: DatasetTableModel, thumbnails: CountingCache, tmp_path: Path
    ) -> None:
        """The cell gives the small picture, the file's name, and the whole path as tooltip."""
        dataset, path = self._saved(thumbnails, tmp_path)
        model.set_dataset(dataset)
        cell = model.index(0, 3)
        picture = model.data(cell, DECORATION_ROLE)
        assert isinstance(picture, QPixmap)
        assert picture.height() == THUMBNAIL_HEIGHT
        assert model.data(cell, DISPLAY_ROLE) == "cover.png"
        assert model.data(cell, TOOLTIP_ROLE) == path
        assert model.picture_columns() == (3,)

    def test_other_cells_are_unchanged_and_the_dataset_is_kept(
        self, model: DatasetTableModel, thumbnails: CountingCache, tmp_path: Path
    ) -> None:
        """An empty cell of the picture column and every other column show their text."""
        dataset, path = self._saved(thumbnails, tmp_path)
        model.set_dataset(dataset)
        assert model.data(model.index(1, 3)) == ""
        assert model.data(model.index(1, 3), DECORATION_ROLE) is None
        assert model.data(model.index(0, 1)) == SRC
        assert model.data(model.index(0, 1), DECORATION_ROLE) is None
        assert dataset.rows[0][3] == path

    def test_cache_is_asked_for_picture_cells_only(
        self, model: DatasetTableModel, thumbnails: CountingCache, tmp_path: Path
    ) -> None:
        """Asking for every cell's picture reaches the cache for the saved picture only."""
        dataset, path = self._saved(thumbnails, tmp_path)
        model.set_dataset(dataset)
        for row in range(model.rowCount()):
            for column in range(model.columnCount()):
                model.data(model.index(row, column), DECORATION_ROLE)
        assert thumbnails.asked == [path]

    def test_path_outside_the_root_is_plain_text(
        self, model: DatasetTableModel, thumbnails: CountingCache, tmp_path: Path
    ) -> None:
        """A picture path outside the downloads folder is shown as its text, never read."""
        outside = str(tmp_path / "cover.png")
        dataset = Dataset("Records", DatasetKind.RECORDS, ("page_url", "file"), ((PAGE, outside),))
        model.set_dataset(dataset)
        assert model.picture_columns() == ()
        assert model.data(model.index(0, 1)) == outside
        assert model.data(model.index(0, 1), DECORATION_ROLE) is None
        assert thumbnails.asked == []

    def test_picture_path_in_another_column_is_plain_text(
        self, model: DatasetTableModel, thumbnails: CountingCache, tmp_path: Path
    ) -> None:
        """Only a column named like the one a download adds is shown as pictures."""
        dataset, path = self._saved(thumbnails, tmp_path)
        renamed = Dataset(dataset.name, dataset.kind, ("page_url", "src", "alt", "picture"), dataset.rows)
        model.set_dataset(renamed)
        assert model.picture_columns() == ()
        assert model.data(model.index(0, 3)) == path
        assert thumbnails.checked == []

    @pytest.mark.parametrize("name", ["file_2", "file_12"])
    def test_numbered_file_column_holds_pictures(
        self, model: DatasetTableModel, thumbnails: CountingCache, tmp_path: Path, name: str
    ) -> None:
        """A second download's ``file_<number>`` column is shown as pictures too."""
        dataset, _ = self._saved(thumbnails, tmp_path)
        renamed = Dataset(dataset.name, dataset.kind, ("page_url", "src", "file", name), dataset.rows)
        model.set_dataset(renamed)
        assert model.picture_columns() == (3,)

    @pytest.mark.parametrize("name", ["files", "file_", "file_x", "profile", "FILE"])
    def test_other_names_are_not_file_columns(
        self, model: DatasetTableModel, thumbnails: CountingCache, tmp_path: Path, name: str
    ) -> None:
        """Names that only look like the download's column are not looked at."""
        dataset, _ = self._saved(thumbnails, tmp_path)
        renamed = Dataset(dataset.name, dataset.kind, ("page_url", "src", "alt", name), dataset.rows)
        model.set_dataset(renamed)
        assert model.picture_columns() == ()

    def test_set_dataset_reads_no_cell_of_other_columns(
        self, model: DatasetTableModel, thumbnails: CountingCache, tmp_path: Path
    ) -> None:
        """A wide table without a file column, even of picture paths, is shown unread."""
        columns = ("page_url",) + tuple(f"c{number}" for number in range(WIDE_COLUMNS))
        cell = str(tmp_path / "downloads" / "cover.png")
        rows = tuple((PAGE,) + (cell,) * WIDE_COLUMNS for _ in range(WIDE_ROWS))
        model.set_dataset(Dataset("Table 1", DatasetKind.TABLE, columns, rows))
        assert model.picture_columns() == ()
        assert thumbnails.checked == []

    def test_only_the_first_non_empty_cells_are_looked_at(
        self, model: DatasetTableModel, thumbnails: CountingCache, tmp_path: Path
    ) -> None:
        """Past ``MAX_PICTURE_SAMPLE_CELLS`` non-empty cells without a picture, none is looked for."""
        dataset, path = self._saved(thumbnails, tmp_path)
        empty = ((PAGE, SRC, "Missing", ""),) * WIDE_ROWS
        others = ((PAGE, SRC, "Page", str(tmp_path / "page.html")),) * MAX_PICTURE_SAMPLE_CELLS
        late = ((PAGE, SRC, "Cover", path),)
        model.set_dataset(Dataset("Images", DatasetKind.IMAGES, dataset.columns, empty + others + late))
        assert model.picture_columns() == ()
        assert len(thumbnails.checked) == MAX_PICTURE_SAMPLE_CELLS

    def test_a_picture_among_the_first_cells_is_found_after_empty_ones(
        self, model: DatasetTableModel, thumbnails: CountingCache, tmp_path: Path
    ) -> None:
        """Empty cells do not count, so a picture right after the first few others is found."""
        dataset, path = self._saved(thumbnails, tmp_path)
        empty = ((PAGE, SRC, "Missing", ""),) * WIDE_ROWS
        others = ((PAGE, SRC, "Page", str(tmp_path / "page.html")),) * (MAX_PICTURE_SAMPLE_CELLS - 1)
        late = ((PAGE, SRC, "Cover", path),)
        model.set_dataset(Dataset("Images", DatasetKind.IMAGES, dataset.columns, empty + others + late))
        assert model.picture_columns() == (3,)

    def test_unreadable_picture_keeps_its_name(
        self, model: DatasetTableModel, thumbnails: CountingCache, tmp_path: Path
    ) -> None:
        """A saved file that cannot be read as a picture shows its name and no picture."""
        path = tmp_path / "downloads" / "broken.png"
        path.write_bytes(b"not a picture")
        dataset = Dataset("Images", DatasetKind.IMAGES, ("page_url", "file"), ((PAGE, str(path)),))
        model.set_dataset(dataset)
        assert model.data(model.index(0, 1), DECORATION_ROLE) is None
        assert model.data(model.index(0, 1)) == "broken.png"
