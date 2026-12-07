import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Final

import pytest
from scrapelab.core.errors import ExportError
from scrapelab.core.exporters.sqlite_exporter import SqliteExporter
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
    ("page_url", "title"),
    ((PAGE, "Crème brûlée ☕ 日本語 𝄞"), (PAGE, "=1+1")),
)
INJECTION: Final[str] = "Robert'); DROP TABLE x;--"
HOSTILE: Final[Dataset] = Dataset(
    INJECTION,
    DatasetKind.RECORDS,
    ("page_url", 'na"me', "1st", "sqlite_master", "a b", "a-b", "Name", "名前", ""),
    ((PAGE, INJECTION, '"; DROP TABLE x; --', "?", "a", "b", "c", "d", "e"),),
)
EMPTY: Final[Dataset] = Dataset("Empty", DatasetKind.TABLE, ("page_url", "a", "b"), ())


class TestSqliteExporter:
    """Behaviour of SqliteExporter: tables, identifiers, bound values and transactions."""

    def test_datasets_round_trip_one_table_each(self, tmp_path: Path) -> None:
        """Each dataset becomes a table of TEXT columns that reads back equal."""
        target = tmp_path / "out.sqlite"
        written = SqliteExporter().export((BOOKS, UNICODE), target)
        assert written == (target,)
        assert self._tables(target) == ["Books", "Unicode"]
        assert self._columns(target, "Books") == [(name, "TEXT") for name in BOOKS.columns]
        assert self._rows(target, "Books") == list(BOOKS.rows)
        assert self._rows(target, "Unicode") == list(UNICODE.rows)

    def test_hostile_names_are_cleaned_and_values_bound(self, tmp_path: Path) -> None:
        """SQL in names and values is never run: identifiers are cleaned, values stored as-is."""
        target = tmp_path / "out.sqlite"
        self._create_table(target, "x")
        SqliteExporter().export((HOSTILE,), target)
        assert self._tables(target) == ["Robert____DROP_TABLE_x___", "x"]
        assert [name for name, _ in self._columns(target, "Robert____DROP_TABLE_x___")] == [
            "page_url",
            "na_me",
            "_1st",
            "_sqlite_master",
            "a_b",
            "a_b_2",
            "Name",
            "__",
            "_",
        ]
        assert self._rows(target, "Robert____DROP_TABLE_x___") == list(HOSTILE.rows)

    def test_names_differing_only_in_case_are_numbered(self, tmp_path: Path) -> None:
        """SQLite compares identifiers without regard to case, so the second is numbered."""
        dataset = Dataset("Case", DatasetKind.TABLE, ("page_url", "Title", "title"), ())
        lower = Dataset("case", DatasetKind.TABLE, ("page_url",), ())
        target = tmp_path / "out.sqlite"
        SqliteExporter().export((dataset, lower), target)
        assert self._tables(target) == ["Case", "case_2"]
        assert [name for name, _ in self._columns(target, "Case")] == [
            "page_url",
            "Title",
            "title_2",
        ]

    def test_names_with_slashes_and_duplicates_after_cleaning(self, tmp_path: Path) -> None:
        """``a/b`` and ``a\\b`` clean to the same table name, so the second is numbered."""
        first = Dataset("a/b", DatasetKind.TABLE, ("page_url",), ())
        second = Dataset("a\\b", DatasetKind.TABLE, ("page_url",), ())
        target = tmp_path / "out.sqlite"
        SqliteExporter().export((first, second), target)
        assert self._tables(target) == ["a_b", "a_b_2"]

    def test_existing_table_is_replaced_and_others_kept(self, tmp_path: Path) -> None:
        """A table of the same name is replaced; unrelated tables are left alone."""
        target = tmp_path / "out.sqlite"
        self._create_table(target, "Books")
        self._create_table(target, "Other")
        SqliteExporter().export((BOOKS,), target)
        assert self._rows(target, "Books") == list(BOOKS.rows)
        assert self._rows(target, "Other") == [("old",)]

    def test_failure_rolls_back_every_table(self, tmp_path: Path) -> None:
        """One transaction: when a later table fails, an earlier replaced table is restored."""
        target = tmp_path / "out.sqlite"
        self._create_table(target, "Books")
        with closing(sqlite3.connect(target)) as connection, connection:
            connection.execute('CREATE VIEW "Unicode" AS SELECT 1')
        with pytest.raises(ExportError) as caught:
            SqliteExporter().export((BOOKS, UNICODE), target)
        assert isinstance(caught.value.__cause__, sqlite3.Error)
        assert self._rows(target, "Books") == [("old",)]

    def test_empty_dataset_creates_an_empty_table(self, tmp_path: Path) -> None:
        """A dataset with columns but no rows becomes a table with no rows."""
        target = tmp_path / "out.sqlite"
        SqliteExporter().export((EMPTY,), target)
        assert [name for name, _ in self._columns(target, "Empty")] == list(EMPTY.columns)
        assert self._rows(target, "Empty") == []

    def test_directory_target_raises_export_error(self, tmp_path: Path) -> None:
        """A target that cannot be opened as a database is reported with its cause."""
        with pytest.raises(ExportError) as caught:
            SqliteExporter().export((BOOKS,), tmp_path)
        assert isinstance(caught.value.__cause__, sqlite3.Error)

    def test_file_that_is_not_a_database_raises_export_error(self, tmp_path: Path) -> None:
        """An existing file of another kind is refused, not overwritten."""
        target = tmp_path / "notes.sqlite"
        target.write_text("not a database " * 100, encoding="utf-8")
        with pytest.raises(ExportError) as caught:
            SqliteExporter().export((BOOKS,), target)
        assert isinstance(caught.value.__cause__, sqlite3.DatabaseError)
        assert target.read_text(encoding="utf-8").startswith("not a database")

    def test_no_datasets_raises_export_error(self, tmp_path: Path) -> None:
        """Exporting nothing is refused."""
        with pytest.raises(ExportError):
            SqliteExporter().export((), tmp_path / "out.sqlite")

    def _create_table(self, path: Path, table: str) -> None:
        """Create a one-column table holding the single value ``old``."""
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute(f'CREATE TABLE "{table}" (value TEXT)')
            connection.execute(f'INSERT INTO "{table}" VALUES (?)', ("old",))

    def _tables(self, path: Path) -> list[str]:
        """Names of the tables in a database, sorted."""
        query = "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        with closing(sqlite3.connect(path)) as connection:
            return [str(name) for (name,) in connection.execute(query)]

    def _columns(self, path: Path, table: str) -> list[tuple[str, str]]:
        """Name and declared type of every column of a table, in order."""
        with closing(sqlite3.connect(path)) as connection:
            info = connection.execute(f'PRAGMA table_info("{table}")').fetchall()
        return [(str(row[1]), str(row[2])) for row in info]

    def _rows(self, path: Path, table: str) -> list[tuple[str, ...]]:
        """Every row of a table, in insertion order."""
        with closing(sqlite3.connect(path)) as connection:
            rows = connection.execute(f'SELECT * FROM "{table}" ORDER BY rowid').fetchall()
        return [tuple(str(value) for value in row) for row in rows]
