from pathlib import Path
from typing import Final

import pytest
from openpyxl import load_workbook
from openpyxl.workbook.workbook import Workbook
from scrapelab.core.errors import ExportError
from scrapelab.core.exporters.xlsx_exporter import CELL_MAX_CHARS, XlsxExporter
from scrapelab.core.models import Dataset, DatasetKind

PAGE: Final[str] = "https://example.com/"
BOOKS: Final[Dataset] = Dataset(
    "Books",
    DatasetKind.TABLE,
    ("page_url", "title", "price"),
    ((PAGE, "A Light in the Attic", "51.77"), (PAGE, "Tipping the Velvet", "53.74")),
)
UNICODE: Final[Dataset] = Dataset(
    "Unicode",
    DatasetKind.RECORDS,
    ("page_url", "café", "名前"),
    ((PAGE, "Crème brûlée ☕", "日本語の本"), (PAGE, "Ωmega — 𝄞", "مرحبا")),
)
FORMULAS: Final[Dataset] = Dataset(
    "Formulas",
    DatasetKind.RECORDS,
    ("page_url", "=HEADER()", "value"),
    ((PAGE, "=1+1", "+1"), (PAGE, "-2", "@SUM(A1:A2)"), (PAGE, "007", "1e5")),
)
EMPTY: Final[Dataset] = Dataset("Empty", DatasetKind.TABLE, ("page_url", "a", "b"), ())
LONG_NAME: Final[str] = "A very long dataset name that Excel cannot hold"


class TestXlsxExporter:
    """Behaviour of XlsxExporter: sheets, text cells, sheet names and failures."""

    def test_datasets_round_trip_one_sheet_each(self, tmp_path: Path) -> None:
        """Each dataset becomes a sheet with a header row and reads back equal."""
        target = tmp_path / "out.xlsx"
        written = XlsxExporter().export((BOOKS, UNICODE), target)
        assert written == (target,)
        workbook = load_workbook(target)
        assert workbook.sheetnames == ["Books", "Unicode"]
        assert self._rows(workbook, "Books") == [BOOKS.columns, *BOOKS.rows]
        assert self._rows(workbook, "Unicode") == [UNICODE.columns, *UNICODE.rows]

    def test_every_cell_is_stored_as_text(self, tmp_path: Path) -> None:
        """Formula-like and number-like cells keep their text and are never calculated."""
        target = tmp_path / "out.xlsx"
        XlsxExporter().export((FORMULAS,), target)
        workbook = load_workbook(target)
        assert self._rows(workbook, "Formulas") == [FORMULAS.columns, *FORMULAS.rows]
        sheet = workbook["Formulas"]
        assert all(cell.data_type == "s" for row in sheet.iter_rows() for cell in row)

    def test_hostile_sheet_names_are_made_valid_and_unique(self, tmp_path: Path) -> None:
        """Forbidden characters, long names, duplicates and reserved names are fixed."""
        names = (
            "Robert'); DROP TABLE x;--",
            "a/b",
            "a\\b",
            "[x]:*?",
            "'quoted'",
            "History",
            LONG_NAME,
            LONG_NAME + " again",
        )
        datasets = tuple(Dataset(name, DatasetKind.TABLE, ("page_url",), ()) for name in names)
        target = tmp_path / "out.xlsx"
        XlsxExporter().export(datasets, target)
        assert load_workbook(target).sheetnames == [
            "Robert'); DROP TABLE x;--",
            "a_b",
            "a_b (2)",
            "_x____",
            "quoted",
            "History_",
            LONG_NAME[:31],
            LONG_NAME[:27] + " (2)",
        ]

    def test_names_differing_only_in_case_are_numbered(self, tmp_path: Path) -> None:
        """Excel compares sheet names without regard to case."""
        lower = Dataset("books", DatasetKind.TABLE, ("page_url",), ())
        target = tmp_path / "out.xlsx"
        XlsxExporter().export((BOOKS, lower), target)
        assert load_workbook(target).sheetnames == ["Books", "books (2)"]

    def test_control_characters_are_replaced(self, tmp_path: Path) -> None:
        """Characters Excel cannot store become U+FFFD; tab and newline are kept."""
        dataset = Dataset("Control", DatasetKind.TABLE, ("page_url",), (("a\x00b\x1fc\td\ne",),))
        target = tmp_path / "out.xlsx"
        XlsxExporter().export((dataset,), target)
        assert self._rows(load_workbook(target), "Control")[1] == ("a�b�c\td\ne",)

    def test_empty_dataset_writes_only_the_header(self, tmp_path: Path) -> None:
        """A dataset with columns but no rows becomes a sheet with a header row."""
        target = tmp_path / "out.xlsx"
        XlsxExporter().export((EMPTY,), target)
        assert self._rows(load_workbook(target), "Empty") == [EMPTY.columns]

    def test_empty_cell_reads_back_empty(self, tmp_path: Path) -> None:
        """An empty string is stored as an empty cell."""
        dataset = Dataset("Blank", DatasetKind.TABLE, ("page_url", "a"), ((PAGE, ""),))
        target = tmp_path / "out.xlsx"
        XlsxExporter().export((dataset,), target)
        assert self._rows(load_workbook(target), "Blank") == [("page_url", "a"), (PAGE, "")]

    def test_overlong_cell_raises_export_error(self, tmp_path: Path) -> None:
        """A cell longer than Excel allows is refused instead of being cut silently."""
        rows = (("x" * (CELL_MAX_CHARS + 1),),)
        dataset = Dataset("Long", DatasetKind.TABLE, ("page_url",), rows)
        target = tmp_path / "out.xlsx"
        with pytest.raises(ExportError, match="characters"):
            XlsxExporter().export((dataset,), target)
        assert not target.exists()

    def test_directory_target_raises_export_error(self, tmp_path: Path) -> None:
        """A target that cannot be written as a file is reported with its cause."""
        with pytest.raises(ExportError) as caught:
            XlsxExporter().export((BOOKS,), tmp_path)
        assert isinstance(caught.value.__cause__, OSError)

    def test_no_datasets_raises_export_error(self, tmp_path: Path) -> None:
        """A workbook needs at least one sheet, so exporting nothing is refused."""
        with pytest.raises(ExportError):
            XlsxExporter().export((), tmp_path / "out.xlsx")

    def _rows(self, workbook: Workbook, sheet_name: str) -> list[tuple[str, ...]]:
        """Read every row of a sheet as text, with empty cells as empty strings."""
        sheet = workbook[sheet_name]
        return [
            tuple("" if value is None else str(value) for value in row)
            for row in sheet.iter_rows(values_only=True)
        ]
