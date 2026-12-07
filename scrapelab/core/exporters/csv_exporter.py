import csv
import re
from pathlib import Path
from typing import Final

from scrapelab.core.errors import ExportError
from scrapelab.core.exporters.exporter import Exporter
from scrapelab.core.limits import MAX_DATASETS
from scrapelab.core.models import Dataset

CSV_ENCODING: Final[str] = "utf-8-sig"
FORMULA_PREFIXES: Final[tuple[str, ...]] = ("=", "+", "-", "@", "\t", "\r")
FORMULA_ESCAPE: Final[str] = "'"
NOT_FILE_SAFE: Final[re.Pattern[str]] = re.compile(r"[^\w-]+")
FILE_NAME_PART_MAX_CHARS: Final[int] = 64
DEFAULT_FILE_NAME_PART: Final[str] = "dataset"


class CsvExporter(Exporter):
    """Writes one CSV file per dataset, escaping cells a spreadsheet would run as a formula.

    Files are UTF-8 with a byte order mark, so Excel reads accents and other scripts
    correctly, and start with a header row of column names. A cell (header included) that
    starts with ``=``, ``+``, ``-``, ``@``, a tab or a carriage return is written with a
    single quote in front, so a spreadsheet shows it as text instead of running it.

    With one dataset the target file itself is written. With several, each goes to
    ``<stem>-<name><suffix>`` beside the target, where ``<name>`` is the dataset name with
    every run of characters other than letters, digits, ``_`` and ``-`` replaced by ``_``,
    cut to ``FILE_NAME_PART_MAX_CHARS`` characters, and followed by ``-2``, ``-3`` and so on
    when two names would otherwise give the same file (compared without regard to case).
    """

    def export(self, datasets: tuple[Dataset, ...], target: Path) -> tuple[Path, ...]:
        """Write each dataset to its own CSV file.

        Args:
            datasets: The datasets to write, at most ``MAX_DATASETS``, in the order shown.
            target: The file the user chose. Several datasets are written beside it.

        Returns:
            The files written, one per dataset, in the order of ``datasets``.

        Raises:
            ExportError: If there is nothing to write, the target names no file, or a file
                cannot be written. Files written before the failure are left in place.
        """
        if not datasets:
            raise ExportError("there are no datasets to export")
        if not target.name:
            raise ExportError(f"{target} does not name a file")
        paths = self._paths_for(datasets, target)
        # Bounded: at most MAX_DATASETS datasets, each checked by ExportService.
        for dataset, path in zip(datasets, paths, strict=True):
            assert path.parent == target.parent, "every file is written beside the target"
            self._write(dataset, path)
        return paths

    def _paths_for(self, datasets: tuple[Dataset, ...], target: Path) -> tuple[Path, ...]:
        """Choose one file per dataset: the target itself, or unique names beside it."""
        if len(datasets) == 1:
            return (target,)
        parts = self._unique_parts(tuple(self._file_safe(dataset.name) for dataset in datasets))
        return tuple(target.with_name(f"{target.stem}-{part}{target.suffix}") for part in parts)

    def _file_safe(self, name: str) -> str:
        """Turn a dataset name into a part of a file name that names no folder."""
        cleaned = NOT_FILE_SAFE.sub("_", name)[:FILE_NAME_PART_MAX_CHARS].strip("_")
        return cleaned or DEFAULT_FILE_NAME_PART

    def _unique_parts(self, parts: tuple[str, ...]) -> tuple[str, ...]:
        """Number repeated file name parts so that no two files collide.

        Raises:
            ExportError: If no free name is found within ``MAX_DATASETS`` attempts.
        """
        used: set[str] = set()
        unique: list[str] = []
        for part in parts:
            unique.append(self._claim(part, used))
        return tuple(unique)

    def _claim(self, part: str, used: set[str]) -> str:
        """Return ``part`` or the first numbered form of it not in ``used``, and record it.

        Raises:
            ExportError: If no free name is found within ``MAX_DATASETS`` attempts.
        """
        for number in range(1, MAX_DATASETS + 2):
            candidate = part if number == 1 else f"{part}-{number}"
            if candidate.casefold() not in used:
                used.add(candidate.casefold())
                return candidate
        raise ExportError(f"more than {MAX_DATASETS} datasets share the file name {part!r}")

    def _write(self, dataset: Dataset, path: Path) -> None:
        """Write one dataset, header first, to one CSV file.

        Raises:
            ExportError: If the file cannot be created or a cell cannot be encoded.
        """
        try:
            with path.open("w", encoding=CSV_ENCODING, newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(self._escaped(dataset.columns))
                # Bounded: Dataset rows are limited to MAX_ROWS_PER_DATASET upstream.
                writer.writerows(self._escaped(row) for row in dataset.rows)
        except (OSError, UnicodeError, csv.Error) as error:
            raise ExportError(f"could not write {path}: {error}") from error

    def _escaped(self, cells: tuple[str, ...]) -> tuple[str, ...]:
        """Prefix a single quote to every cell a spreadsheet would treat as a formula."""
        return tuple(
            FORMULA_ESCAPE + cell if cell.startswith(FORMULA_PREFIXES) else cell for cell in cells
        )
