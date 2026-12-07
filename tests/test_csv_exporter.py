import csv
from pathlib import Path
from typing import Final

import pytest
from scrapelab.core.errors import ExportError
from scrapelab.core.exporters.csv_exporter import CsvExporter
from scrapelab.core.models import Dataset, DatasetKind

PAGE: Final[str] = "https://example.com/"
BOOKS: Final[Dataset] = Dataset(
    "Books",
    DatasetKind.TABLE,
    ("page_url", "title", "price"),
    ((PAGE, "A Light in the Attic", "51.77"), (PAGE, "Tipping the Velvet", "53.74")),
)
LINKS: Final[Dataset] = Dataset(
    "Links", DatasetKind.LINKS, ("page_url", "text", "href"), ((PAGE, "Home", PAGE),)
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
    (
        (PAGE, "=1+1", "+1"),
        (PAGE, "-2", "@SUM(A1:A2)"),
        (PAGE, "\tTAB", "\rCR"),
        (PAGE, "a=b", ""),
    ),
)
HIDDEN_FORMULAS: Final[Dataset] = Dataset(
    "Hidden",
    DatasetKind.RECORDS,
    ("page_url", "cell"),
    (
        (PAGE, " =1+2"),
        (PAGE, "\n=1+2"),
        (PAGE, "\u00a0=1"),
        (PAGE, "\uff1d1+2"),
        (PAGE, "\uff0b1"),
        (PAGE, "\uff0d1"),
        (PAGE, "\uff20SUM(A1)"),
        (PAGE, "x;=1+2"),
        (PAGE, "a,=1"),
        (PAGE, "plain"),
    ),
)
EXPECTED_HIDDEN: Final[tuple[str, ...]] = (
    "' =1+2",
    "'\n=1+2",
    "'\u00a0=1",
    "'\uff1d1+2",
    "'\uff0b1",
    "'\uff0d1",
    "'\uff20SUM(A1)",
    "x;=1+2",
    "a,=1",
    "plain",
)
EMPTY: Final[Dataset] = Dataset("Empty", DatasetKind.TABLE, ("page_url", "a", "b"), ())
BOM: Final[bytes] = b"\xef\xbb\xbf"


class TestCsvExporter:
    """Behaviour of CsvExporter: file names, encoding, escaping and failures."""

    def test_single_dataset_round_trips(self, tmp_path: Path) -> None:
        """One dataset is written to exactly the target, header first, and reads back equal."""
        target = tmp_path / "out.csv"
        written = CsvExporter().export((BOOKS,), target)
        assert written == (target,)
        assert self._read(target) == [list(BOOKS.columns), *map(list, BOOKS.rows)]

    def test_file_starts_with_byte_order_mark(self, tmp_path: Path) -> None:
        """The file is UTF-8 with a BOM, so Excel detects the encoding."""
        target = tmp_path / "out.csv"
        CsvExporter().export((BOOKS,), target)
        assert target.read_bytes().startswith(BOM)

    def test_rows_end_with_crlf_and_no_blank_lines(self, tmp_path: Path) -> None:
        """Rows are written with the csv module's line endings and no doubled newlines."""
        target = tmp_path / "out.csv"
        CsvExporter().export((BOOKS,), target)
        assert target.read_bytes().count(b"\r\n") == len(BOOKS.rows) + 1
        assert b"\r\r\n" not in target.read_bytes()

    def test_several_datasets_are_written_beside_the_target(self, tmp_path: Path) -> None:
        """Each dataset gets ``<stem>-<name><suffix>`` in the target's folder."""
        target = tmp_path / "export.csv"
        written = CsvExporter().export((BOOKS, LINKS), target)
        assert written == (tmp_path / "export-Books.csv", tmp_path / "export-Links.csv")
        assert not target.exists()
        assert self._read(written[1]) == [list(LINKS.columns), *map(list, LINKS.rows)]

    def test_unicode_round_trips(self, tmp_path: Path) -> None:
        """Accents, CJK, Arabic, symbols and characters outside the BMP survive."""
        target = tmp_path / "unicode.csv"
        CsvExporter().export((UNICODE,), target)
        assert self._read(target) == [list(UNICODE.columns), *map(list, UNICODE.rows)]

    def test_formula_like_cells_are_escaped(self, tmp_path: Path) -> None:
        """Cells starting with ``= + - @``, tab or CR get a leading quote, headers included."""
        target = tmp_path / "formulas.csv"
        CsvExporter().export((FORMULAS,), target)
        assert self._read(target) == [
            ["page_url", "'=HEADER()", "value"],
            [PAGE, "'=1+1", "'+1"],
            [PAGE, "'-2", "'@SUM(A1:A2)"],
            [PAGE, "'\tTAB", "'\rCR"],
            [PAGE, "a=b", ""],
        ]

    def test_hostile_names_stay_in_the_target_folder(self, tmp_path: Path) -> None:
        """Quotes, SQL, slashes and ``..`` in dataset names never leave the folder."""
        names = ("Robert'); DROP TABLE x;--", "../../escape", "a/b", "a\\b", "C:\\evil")
        datasets = tuple(Dataset(name, DatasetKind.TABLE, ("page_url",), ()) for name in names)
        written = CsvExporter().export(datasets, tmp_path / "out.csv")
        assert [path.name for path in written] == [
            "out-Robert_DROP_TABLE_x_--.csv",
            "out-escape.csv",
            "out-a_b.csv",
            "out-a_b-2.csv",
            "out-C_evil.csv",
        ]
        assert all(path.parent == tmp_path and path.is_file() for path in written)

    def test_names_differing_only_in_case_get_distinct_files(self, tmp_path: Path) -> None:
        """Names that collide on a case-insensitive file system are numbered."""
        lower = Dataset("links", DatasetKind.LINKS, ("page_url",), ())
        written = CsvExporter().export((LINKS, lower), tmp_path / "out.csv")
        assert [path.name for path in written] == ["out-Links.csv", "out-links-2.csv"]

    def test_name_without_safe_characters_gets_a_default(self, tmp_path: Path) -> None:
        """A name made only of punctuation still gives a usable file name."""
        dots = Dataset("..", DatasetKind.TABLE, ("page_url",), ())
        written = CsvExporter().export((dots, BOOKS), tmp_path / "out.csv")
        assert written[0].name == "out-dataset.csv"

    def test_empty_dataset_writes_only_the_header(self, tmp_path: Path) -> None:
        """A dataset with columns but no rows becomes a header row."""
        target = tmp_path / "empty.csv"
        CsvExporter().export((EMPTY,), target)
        assert self._read(target) == [list(EMPTY.columns)]

    def test_directory_target_raises_export_error(self, tmp_path: Path) -> None:
        """A target that cannot be opened as a file is reported with its cause."""
        with pytest.raises(ExportError) as caught:
            CsvExporter().export((BOOKS,), tmp_path)
        assert isinstance(caught.value.__cause__, OSError)

    def test_missing_folder_raises_export_error(self, tmp_path: Path) -> None:
        """A target in a folder that does not exist is reported with its cause."""
        with pytest.raises(ExportError) as caught:
            CsvExporter().export((BOOKS,), tmp_path / "missing" / "out.csv")
        assert isinstance(caught.value.__cause__, OSError)

    def test_no_datasets_raises_export_error(self, tmp_path: Path) -> None:
        """Exporting nothing is refused instead of silently writing no file."""
        with pytest.raises(ExportError):
            CsvExporter().export((), tmp_path / "out.csv")

    def test_every_cell_is_quoted(self, tmp_path: Path) -> None:
        """Every cell is in double quotes, so no separator inside a cell can split it."""
        target = tmp_path / "out.csv"
        CsvExporter().export((HIDDEN_FORMULAS,), target)
        text = target.read_bytes().decode("utf-8-sig")
        assert text.startswith('"page_url","cell"\r\n')
        assert f'"{PAGE}","x;=1+2"\r\n' in text

    def test_formula_behind_whitespace_or_in_full_width_is_escaped(self, tmp_path: Path) -> None:
        """Leading whitespace and full-width ``= + - @`` cannot hide a formula; reads back."""
        target = tmp_path / "hidden.csv"
        CsvExporter().export((HIDDEN_FORMULAS,), target)
        cells = tuple(row[1] for row in self._read(target)[1:])
        assert cells == EXPECTED_HIDDEN

    def test_write_failure_is_worded_plainly(self, tmp_path: Path) -> None:
        """A failed write says why in plain words, without the system's error text."""
        with pytest.raises(ExportError, match="could not write") as caught:
            CsvExporter().export((BOOKS,), tmp_path)
        assert "Errno" not in str(caught.value)
        assert "WinError" not in str(caught.value)

    def test_file_beside_the_target_that_links_out_is_refused(self, tmp_path: Path) -> None:
        """A link named like one of the files beside the target cannot send it elsewhere."""
        folder = tmp_path / "out"
        folder.mkdir()
        outside = tmp_path / "elsewhere.csv"
        try:
            (folder / "export-Links.csv").symlink_to(outside)
        except OSError:
            pytest.skip("this system does not let the test create a symbolic link")
        with pytest.raises(ExportError, match="outside the export folder"):
            CsvExporter().export((BOOKS, LINKS), folder / "export.csv")
        assert not outside.exists()

    def _read(self, path: Path) -> list[list[str]]:
        """Read a CSV file the way a careful consumer would."""
        with path.open(encoding="utf-8-sig", newline="") as handle:
            return list(csv.reader(handle))
