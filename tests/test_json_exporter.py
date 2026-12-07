import json
from pathlib import Path
from typing import Final

import pytest
from scrapelab.core.errors import ExportError
from scrapelab.core.exporters.json_exporter import JsonExporter
from scrapelab.core.models import Dataset, DatasetKind

PAGE: Final[str] = "https://example.com/"
BOOKS: Final[Dataset] = Dataset(
    "Books",
    DatasetKind.TABLE,
    ("page_url", "title", "price"),
    ((PAGE, "A Light in the Attic", "51.77"), (PAGE, "Tipping the Velvet", "53.74")),
)
HOSTILE: Final[Dataset] = Dataset(
    "Robert'); DROP TABLE x;--",
    DatasetKind.RECORDS,
    ("page_url", "../../etc/passwd", 'quote"d', "=1+1"),
    ((PAGE, "a/b\\c", "Ωmega — 日本語 𝄞", "=HYPERLINK(\"http://evil\")"),),
)
EMPTY: Final[Dataset] = Dataset("Empty", DatasetKind.TABLE, ("page_url", "a"), ())


class TestJsonExporter:
    """Behaviour of JsonExporter: layout, encoding, names and failures."""

    def test_datasets_round_trip_as_lists_of_objects(self, tmp_path: Path) -> None:
        """Each dataset becomes a list of objects keyed by column, under its own name."""
        target = tmp_path / "out.json"
        written = JsonExporter().export((BOOKS, HOSTILE), target)
        assert written == (target,)
        assert json.loads(target.read_text(encoding="utf-8")) == {
            dataset.name: [dict(zip(dataset.columns, row, strict=True)) for row in dataset.rows]
            for dataset in (BOOKS, HOSTILE)
        }

    def test_dataset_and_column_order_is_kept(self, tmp_path: Path) -> None:
        """Datasets and columns appear in the order they were given."""
        target = tmp_path / "out.json"
        JsonExporter().export((HOSTILE, BOOKS), target)
        document = json.loads(target.read_text(encoding="utf-8"))
        assert list(document) == [HOSTILE.name, BOOKS.name]
        assert list(document[BOOKS.name][0]) == list(BOOKS.columns)

    def test_unicode_is_written_as_itself(self, tmp_path: Path) -> None:
        """Non-ASCII text is stored as UTF-8 characters, not as escape sequences."""
        target = tmp_path / "out.json"
        JsonExporter().export((HOSTILE,), target)
        text = target.read_text(encoding="utf-8")
        assert "Ωmega — 日本語 𝄞" in text
        assert "\\u" not in text

    def test_file_is_indented(self, tmp_path: Path) -> None:
        """The file is spread over several lines so a person can read it."""
        target = tmp_path / "out.json"
        JsonExporter().export((BOOKS,), target)
        assert len(target.read_text(encoding="utf-8").splitlines()) > 1

    def test_formula_like_cells_are_not_escaped(self, tmp_path: Path) -> None:
        """JSON is never run as a formula, so cells are stored unchanged."""
        target = tmp_path / "out.json"
        JsonExporter().export((HOSTILE,), target)
        record = json.loads(target.read_text(encoding="utf-8"))[HOSTILE.name][0]
        assert record["=1+1"] == "=HYPERLINK(\"http://evil\")"

    def test_empty_dataset_becomes_an_empty_list(self, tmp_path: Path) -> None:
        """A dataset without rows is present, as an empty list."""
        target = tmp_path / "out.json"
        JsonExporter().export((EMPTY,), target)
        assert json.loads(target.read_text(encoding="utf-8")) == {"Empty": []}

    def test_duplicate_dataset_names_raise_export_error(self, tmp_path: Path) -> None:
        """Two datasets with one name would overwrite each other, so they are refused."""
        target = tmp_path / "out.json"
        with pytest.raises(ExportError, match="unique"):
            JsonExporter().export((BOOKS, BOOKS), target)
        assert not target.exists()

    def test_directory_target_raises_export_error(self, tmp_path: Path) -> None:
        """A target that cannot be written as a file is reported with its cause."""
        with pytest.raises(ExportError) as caught:
            JsonExporter().export((BOOKS,), tmp_path)
        assert isinstance(caught.value.__cause__, OSError)

    def test_unencodable_text_leaves_no_file(self, tmp_path: Path) -> None:
        """A lone surrogate cannot be UTF-8, so the export fails before the file is created."""
        broken = Dataset("Broken", DatasetKind.TABLE, ("page_url",), (("\ud800",),))
        target = tmp_path / "out.json"
        with pytest.raises(ExportError) as caught:
            JsonExporter().export((broken,), target)
        assert isinstance(caught.value.__cause__, UnicodeError)
        assert not target.exists()

    def test_no_datasets_raises_export_error(self, tmp_path: Path) -> None:
        """Exporting nothing is refused."""
        with pytest.raises(ExportError):
            JsonExporter().export((), tmp_path / "out.json")
