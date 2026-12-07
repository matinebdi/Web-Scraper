import csv
import re
from pathlib import Path
from typing import Final

from scrapelab.core.errors import ExportError
from scrapelab.core.exporters.export_folder import ExportFolder
from scrapelab.core.exporters.exporter import Exporter
from scrapelab.core.limits import MAX_DATASETS
from scrapelab.core.models import Dataset

CSV_ENCODING: Final[str] = "utf-8-sig"
FORMULA_STARTS: Final[frozenset[str]] = frozenset(
    {"=", "+", "-", "@", "\uff1d", "\uff0b", "\uff0d", "\uff20"}
)
CONTROL_STARTS: Final[tuple[str, ...]] = ("\t", "\r")
FORMULA_ESCAPE: Final[str] = "'"
NOT_FILE_SAFE: Final[re.Pattern[str]] = re.compile(r"[^\w-]+")
FILE_NAME_PART_MAX_CHARS: Final[int] = 64
DEFAULT_FILE_NAME_PART: Final[str] = "dataset"


class CsvExporter(Exporter):
    """Writes one CSV file per dataset, escaping cells a spreadsheet would run as a formula.

    Files are UTF-8 with a byte order mark, so Excel reads accents and other scripts
    correctly, and start with a header row of column names. Every cell is quoted, so a
    spreadsheet that splits on another separator, such as ``;``, cannot split a cell into
    two. A cell (header included) is written with a single quote in front, so a
    spreadsheet shows it as text instead of running it, when it starts with a tab or a
    carriage return, or when its first character after any leading whitespace is one of
    the ``FORMULA_STARTS``: ``=``, ``+``, ``-``, ``@`` or their full-width forms
    (U+FF1D, U+FF0B, U+FF0D, U+FF20).

    With one dataset the target file itself is written. With several, each goes to
    ``<stem>-<name><suffix>`` beside the target, where ``<name>`` is the dataset name with
    every run of characters other than letters, digits, ``_`` and ``-`` replaced by ``_``,
    cut to ``FILE_NAME_PART_MAX_CHARS`` characters, and followed by ``-2``, ``-3`` and so on
    when two names would otherwise give the same file (compared without regard to case).
    Each of those files is resolved and must stay inside the target's folder (an
    ``ExportFolder`` for it), so a link beside the target cannot send a file elsewhere.
    The XLSX exporter needs no such escaping: it stores every cell as text.
    """

    def export(self, datasets: tuple[Dataset, ...], target: Path) -> tuple[Path, ...]:
        """Write each dataset to its own CSV file.

        Args:
            datasets: The datasets to write, at most ``MAX_DATASETS``, in the order shown.
            target: The file the user chose. Several datasets are written beside it.

        Returns:
            The files written, one per dataset, in the order of ``datasets``.

        Raises:
            ExportError: If there is nothing to write, the target names no file, a file
                beside the target resolves outside the target's folder, or a file cannot
                be written. Files written before the failure are left in place.
        """
        if not datasets:
            raise ExportError("there are no datasets to export")
        if not target.name:
            raise ExportError(f"{target} does not name a file")
        paths = self._paths_for(datasets, target)
        # Bounded: at most MAX_DATASETS datasets, each checked by ExportService.
        for dataset, path in zip(datasets, paths, strict=True):
            self._write(dataset, path)
        return paths

    def _paths_for(self, datasets: tuple[Dataset, ...], target: Path) -> tuple[Path, ...]:
        """Choose one file per dataset: the target itself, or unique names beside it.

        Raises:
            ExportError: If a file beside the target resolves outside the target's folder.
        """
        if len(datasets) == 1:
            return (target,)
        parts = self._unique_parts(tuple(self._file_safe(dataset.name) for dataset in datasets))
        folder = ExportFolder(target.parent)
        return tuple(
            folder.confine(target.with_name(f"{target.stem}-{part}{target.suffix}"))
            for part in parts
        )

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
                writer = csv.writer(handle, quoting=csv.QUOTE_ALL)
                writer.writerow(self._escaped(dataset.columns))
                # Bounded: Dataset rows are limited to MAX_ROWS_PER_DATASET upstream.
                writer.writerows(self._escaped(row) for row in dataset.rows)
        except (OSError, UnicodeError, csv.Error) as error:
            raise self._write_failure(path, error) from error

    def _escaped(self, cells: tuple[str, ...]) -> tuple[str, ...]:
        """Prefix a single quote to every cell a spreadsheet would treat as a formula."""
        return tuple(FORMULA_ESCAPE + cell if self._is_formula(cell) else cell for cell in cells)

    def _is_formula(self, cell: str) -> bool:
        """Whether a spreadsheet could read the cell as a formula or a control sequence."""
        return cell.startswith(CONTROL_STARTS) or cell.lstrip()[:1] in FORMULA_STARTS
