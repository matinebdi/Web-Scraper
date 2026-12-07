import json
from pathlib import Path
from typing import Final

from scrapelab.core.errors import ExportError
from scrapelab.core.exporters.exporter import Exporter
from scrapelab.core.models import Dataset

JSON_ENCODING: Final[str] = "utf-8"
JSON_INDENT: Final[int] = 2


class JsonExporter(Exporter):
    """Writes all datasets into one JSON file, each as a list of objects.

    The file holds one object keyed by dataset name. Each value is a list with one object
    per row, keyed by column name, in column order. A dataset without rows becomes an empty
    list, so its column names are not kept. The file is UTF-8 and keeps every character as
    itself instead of a Unicode escape sequence. Cells are not escaped for spreadsheets,
    because JSON is never run as a formula.
    """

    def export(self, datasets: tuple[Dataset, ...], target: Path) -> tuple[Path, ...]:
        """Write every dataset into the target file.

        Args:
            datasets: The datasets to write, with unique names, in the order shown.
            target: The JSON file to create or overwrite.

        Returns:
            The target file, the only file written.

        Raises:
            ExportError: If there is nothing to write, two datasets share a name, the data
                cannot be encoded, or the file cannot be written.
        """
        if not datasets:
            raise ExportError("there are no datasets to export")
        names = [dataset.name for dataset in datasets]
        if len(set(names)) != len(names):
            raise ExportError(f"dataset names must be unique in one JSON file, got {names}")
        document = {dataset.name: self._records(dataset) for dataset in datasets}
        try:
            # Encoded completely before the file is opened, so a value that cannot be
            # encoded never leaves half a file behind.
            data = json.dumps(document, ensure_ascii=False, indent=JSON_INDENT).encode(
                JSON_ENCODING
            )
            target.write_bytes(data)
        except (OSError, UnicodeError) as error:
            raise ExportError(f"could not write {target}: {error}") from error
        return (target,)

    def _records(self, dataset: Dataset) -> list[dict[str, str]]:
        """Turn the rows of one dataset into objects keyed by column name."""
        # Bounded: Dataset rows are limited to MAX_ROWS_PER_DATASET upstream.
        return [dict(zip(dataset.columns, row, strict=True)) for row in dataset.rows]
