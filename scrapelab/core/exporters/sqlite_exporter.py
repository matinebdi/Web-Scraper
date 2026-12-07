import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Final

from scrapelab.core.errors import ExportError
from scrapelab.core.exporters.exporter import Exporter
from scrapelab.core.models import Dataset

NOT_IDENTIFIER_CHARACTERS: Final[re.Pattern[str]] = re.compile(r"[^A-Za-z0-9_]")
SAFE_IDENTIFIER: Final[re.Pattern[str]] = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
IDENTIFIER_MAX_CHARS: Final[int] = 64
IDENTIFIER_PREFIX: Final[str] = "_"
RESERVED_IDENTIFIER_PREFIX: Final[str] = "sqlite_"


class SqliteExporter(Exporter):
    """Writes one SQLite database with a table per dataset, using clean names and bound values.

    Every column is ``TEXT``. Table and column names are cleaned before they reach SQL:
    each character other than an ASCII letter, digit or ``_`` becomes ``_``, the name is cut
    to ``IDENTIFIER_MAX_CHARS`` characters, a name that is empty, starts with a digit or
    starts with ``sqlite_`` (reserved by SQLite) gets a leading ``_``, and a name already
    taken (compared without regard to case, as SQLite does) gets ``_2``, ``_3`` and so on.
    Identifiers are always double-quoted and values are always bound as ``?`` parameters,
    so no text from a page is ever read as SQL.

    A table of the same name already in the file is replaced. All tables are written in one
    transaction: if anything fails, the file keeps the tables it had before.
    """

    def export(self, datasets: tuple[Dataset, ...], target: Path) -> tuple[Path, ...]:
        """Write every dataset to its own table of one database.

        Args:
            datasets: The datasets to write, at most ``MAX_DATASETS``, in the order shown.
            target: The database file to create, or to add the tables to.

        Returns:
            The target file, the only file written.

        Raises:
            ExportError: If there is nothing to write, or the database cannot be opened or
                written.
        """
        if not datasets:
            raise ExportError("there are no datasets to export")
        tables = self._unique(tuple(self._identifier(dataset.name) for dataset in datasets))
        try:
            # The second context manager commits on success and rolls back on any error;
            # isolation_level=None leaves BEGIN to us, so the DROP statements are inside
            # the same transaction as the inserts.
            with closing(sqlite3.connect(target, isolation_level=None)) as connection, connection:
                connection.execute("BEGIN")
                # Bounded: at most MAX_DATASETS datasets, each checked by ExportService.
                for dataset, table in zip(datasets, tables, strict=True):
                    self._write_table(connection, table, dataset)
        except (sqlite3.Error, OSError) as error:
            raise ExportError(f"could not write {target}: {error}") from error
        return (target,)

    def _write_table(self, connection: sqlite3.Connection, table: str, dataset: Dataset) -> None:
        """Replace one table with the columns and rows of one dataset."""
        columns = self._unique(tuple(self._identifier(column) for column in dataset.columns))
        definitions = ", ".join(f"{self._quoted(column)} TEXT" for column in columns)
        placeholders = ", ".join("?" for _ in columns)
        quoted_table = self._quoted(table)
        connection.execute(f"DROP TABLE IF EXISTS {quoted_table}")
        connection.execute(f"CREATE TABLE {quoted_table} ({definitions})")
        # Bounded: Dataset rows are limited to MAX_ROWS_PER_DATASET upstream.
        connection.executemany(f"INSERT INTO {quoted_table} VALUES ({placeholders})", dataset.rows)

    def _identifier(self, name: str) -> str:
        """Clean one name into a valid, unquoted SQLite identifier."""
        cleaned = NOT_IDENTIFIER_CHARACTERS.sub("_", name)
        if not cleaned or cleaned[0].isdigit() or cleaned.lower().startswith(
            RESERVED_IDENTIFIER_PREFIX
        ):
            cleaned = IDENTIFIER_PREFIX + cleaned
        return cleaned[:IDENTIFIER_MAX_CHARS]

    def _unique(self, names: tuple[str, ...]) -> tuple[str, ...]:
        """Number repeated identifiers so each is unique without regard to case.

        Raises:
            ExportError: If a name cannot be made unique, which only a bug can cause.
        """
        used: set[str] = set()
        unique: list[str] = []
        for name in names:
            unique.append(self._claim(name, used, len(names)))
        return tuple(unique)

    def _claim(self, name: str, used: set[str], count: int) -> str:
        """Return ``name`` or the first numbered form of it not in ``used``, and record it.

        Among ``count`` names at most ``count - 1`` others are taken, and the numbered forms
        all differ from each other, so one of the first ``count + 1`` forms is always free.

        Raises:
            ExportError: If no free form is found within ``count + 1`` attempts.
        """
        for number in range(1, count + 2):
            suffix = "" if number == 1 else f"_{number}"
            candidate = name[: IDENTIFIER_MAX_CHARS - len(suffix)] + suffix
            if candidate.casefold() not in used:
                used.add(candidate.casefold())
                return candidate
        raise ExportError(f"could not make the identifier {name!r} unique")

    def _quoted(self, identifier: str) -> str:
        """Double-quote an identifier that has already been cleaned."""
        assert SAFE_IDENTIFIER.fullmatch(identifier), f"unclean identifier {identifier!r}"
        return f'"{identifier}"'
