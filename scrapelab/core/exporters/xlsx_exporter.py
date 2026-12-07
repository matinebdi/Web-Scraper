import re
from io import BytesIO
from pathlib import Path
from typing import Final

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import Cell
from openpyxl.utils.exceptions import IllegalCharacterError
from openpyxl.worksheet._write_only import WriteOnlyWorksheet

from scrapelab.core.errors import ExportError
from scrapelab.core.exporters.exporter import Exporter
from scrapelab.core.limits import MAX_DATASETS
from scrapelab.core.models import Dataset

SHEET_NAME_MAX_CHARS: Final[int] = 31
NOT_SHEET_SAFE: Final[re.Pattern[str]] = re.compile(r"[\[\]:*?/\\\x00-\x1f\x7f]")
SHEET_NAME_TRIM: Final[str] = " '"
DEFAULT_SHEET_NAME: Final[str] = "Sheet"
RESERVED_SHEET_NAMES: Final[frozenset[str]] = frozenset({"history"})
CELL_MAX_CHARS: Final[int] = 32_767
NOT_CELL_SAFE: Final[re.Pattern[str]] = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
REPLACEMENT_CHARACTER: Final[str] = "�"
TEXT_DATA_TYPE: Final[str] = "s"


class XlsxExporter(Exporter):
    """Writes one Excel workbook with a sheet per dataset, storing every cell as text.

    Each sheet starts with a header row of column names. Every cell, header included, is
    stored as a string, so a value such as ``=1+1`` is shown as typed and never calculated.
    An empty string becomes an empty cell. Control characters Excel cannot store (all below
    U+0020 except tab, line feed and carriage return) are replaced by U+FFFD.

    Sheet names follow Excel's rules: every square bracket, colon, asterisk, question mark,
    slash, backslash and control character becomes ``_``, leading and trailing spaces and
    apostrophes are dropped, the name is cut to ``SHEET_NAME_MAX_CHARS`` characters,
    ``History`` (reserved by Excel) becomes ``History_``, and a name already taken (compared
    without regard to case) gets `` (2)``, `` (3)`` and so on, cut shorter to make room.

    The whole workbook is built in memory and written in one step, so a failure never
    leaves half a file behind.
    """

    def export(self, datasets: tuple[Dataset, ...], target: Path) -> tuple[Path, ...]:
        """Write every dataset to its own sheet of one workbook.

        Args:
            datasets: The datasets to write, at most ``MAX_DATASETS``, in the order shown.
            target: The workbook file to create or overwrite.

        Returns:
            The target file, the only file written.

        Raises:
            ExportError: If there is nothing to write, a cell is longer than Excel allows,
                or the workbook cannot be written.
        """
        if not datasets:
            raise ExportError("there are no datasets to export")
        # Bounded: at most MAX_DATASETS datasets, each checked by ExportService.
        for dataset in datasets:
            self._check_cell_lengths(dataset)
        names = self._sheet_names(tuple(dataset.name for dataset in datasets))
        try:
            data = self._workbook_bytes(datasets, names)
            target.write_bytes(data)
        except (OSError, ValueError, IllegalCharacterError) as error:
            raise ExportError(f"could not write {target}: {error}") from error
        return (target,)

    def _check_cell_lengths(self, dataset: Dataset) -> None:
        """Refuse a dataset with a cell Excel cannot hold, before anything is written.

        Raises:
            ExportError: If a header or cell is longer than ``CELL_MAX_CHARS`` characters.
        """
        # Bounded: Dataset rows are limited to MAX_ROWS_PER_DATASET upstream.
        longest = max(len(cell) for row in (dataset.columns, *dataset.rows) for cell in row)
        if longest > CELL_MAX_CHARS:
            message = f"dataset {dataset.name!r} has a cell of {longest} characters"
            raise ExportError(f"{message}; Excel allows {CELL_MAX_CHARS}")

    def _workbook_bytes(self, datasets: tuple[Dataset, ...], names: tuple[str, ...]) -> bytes:
        """Build the whole workbook in memory, so a failure never leaves half a file."""
        workbook = Workbook(write_only=True)
        for dataset, name in zip(datasets, names, strict=True):
            self._fill(workbook.create_sheet(name), dataset)
        buffer = BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()

    def _fill(self, sheet: WriteOnlyWorksheet, dataset: Dataset) -> None:
        """Append the header and every row of one dataset to a sheet."""
        sheet.append([self._text_cell(sheet, column) for column in dataset.columns])
        # Bounded: Dataset rows are limited to MAX_ROWS_PER_DATASET upstream.
        for row in dataset.rows:
            sheet.append([self._text_cell(sheet, value) for value in row])

    def _text_cell(self, sheet: WriteOnlyWorksheet, text: str) -> Cell:
        """Build one cell that Excel stores and shows as text."""
        assert len(text) <= CELL_MAX_CHARS, "cell lengths are checked before the workbook"
        cell = WriteOnlyCell(sheet, value=NOT_CELL_SAFE.sub(REPLACEMENT_CHARACTER, text))
        # openpyxl marks text starting with "=" as a formula; force it back to plain text.
        cell.data_type = TEXT_DATA_TYPE
        return cell

    def _sheet_names(self, names: tuple[str, ...]) -> tuple[str, ...]:
        """Turn dataset names into valid, unique sheet names, in the same order.

        Raises:
            ExportError: If no free name is found within ``MAX_DATASETS`` attempts.
        """
        used: set[str] = set()
        unique: list[str] = []
        for name in names:
            unique.append(self._claim(self._sheet_safe(name), used))
        return tuple(unique)

    def _sheet_safe(self, name: str) -> str:
        """Turn one dataset name into a name Excel accepts for a sheet."""
        cleaned = NOT_SHEET_SAFE.sub("_", name)[:SHEET_NAME_MAX_CHARS].strip(SHEET_NAME_TRIM)
        if cleaned.casefold() in RESERVED_SHEET_NAMES:
            return f"{cleaned}_"
        return cleaned or DEFAULT_SHEET_NAME

    def _claim(self, name: str, used: set[str]) -> str:
        """Return ``name`` or the first numbered form of it not in ``used``, and record it.

        Raises:
            ExportError: If no free name is found within ``MAX_DATASETS`` attempts.
        """
        for number in range(1, MAX_DATASETS + 2):
            suffix = "" if number == 1 else f" ({number})"
            candidate = name[: SHEET_NAME_MAX_CHARS - len(suffix)].rstrip(SHEET_NAME_TRIM)
            candidate = f"{candidate or DEFAULT_SHEET_NAME}{suffix}"
            if candidate.casefold() not in used:
                used.add(candidate.casefold())
                return candidate
        raise ExportError(f"more than {MAX_DATASETS} datasets share the sheet name {name!r}")
