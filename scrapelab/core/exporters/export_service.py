from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Final

from scrapelab.core.errors import ExportError
from scrapelab.core.exporters.exporter import Exporter
from scrapelab.core.limits import MAX_DATASETS, MAX_ROWS_PER_DATASET
from scrapelab.core.models import Dataset, ExportFormat


class ExportService:
    """Picks the exporter for a format after confirming the target is inside the export folder.

    The target is resolved first, following ``..`` and symbolic links, and must then lie
    strictly inside ``root``. A target on another drive, outside the folder through ``..``,
    or reached through a link that leads out of the folder is refused before any file is
    touched.

    Attributes:
        root: Folder every export must stay inside, resolved to an absolute path.
    """

    def __init__(self, root: Path, exporters: Mapping[ExportFormat, Exporter]) -> None:
        """Create the service.

        Args:
            root: Folder every export must stay inside. It need not exist yet.
            exporters: The exporter to use for each supported format; copied.

        Raises:
            ValueError: If no exporter is given or ``root`` cannot be resolved.
        """
        if not exporters:
            raise ValueError("at least one exporter is needed")
        try:
            resolved = root.resolve()
        except (OSError, RuntimeError) as error:
            raise ValueError(f"export folder {root} cannot be resolved") from error
        self._root: Final[Path] = resolved
        self._exporters: Final[Mapping[ExportFormat, Exporter]] = MappingProxyType(
            dict(exporters)
        )

    @property
    def root(self) -> Path:
        """Folder every export must stay inside, resolved to an absolute path."""
        return self._root

    def export(
        self, datasets: tuple[Dataset, ...], export_format: ExportFormat, target: Path
    ) -> tuple[Path, ...]:
        """Write the datasets in one format to a file inside the export folder.

        Args:
            datasets: The datasets to write, in the order shown; between 1 and
                ``MAX_DATASETS``, each with at most ``MAX_ROWS_PER_DATASET`` rows.
            export_format: The format to write.
            target: The file to write. A relative path is taken relative to ``root``.

        Returns:
            Every file written, in the order they were written.

        Raises:
            ExportError: If there is nothing to export, a declared limit is exceeded, no
                exporter is registered for the format, the target is not a file path inside
                ``root``, or the exporter fails.
        """
        if not datasets:
            raise ExportError("there are no datasets to export")
        self._check_limits(datasets)
        exporter = self._exporters.get(export_format)
        if exporter is None:
            raise ExportError(f"no exporter is registered for {export_format.value}")
        return exporter.export(datasets, self._inside_root(target))

    def _check_limits(self, datasets: tuple[Dataset, ...]) -> None:
        """Refuse more datasets or rows than the declared limits allow.

        Raises:
            ExportError: If there are more than ``MAX_DATASETS`` datasets or a dataset has
                more than ``MAX_ROWS_PER_DATASET`` rows.
        """
        if len(datasets) > MAX_DATASETS:
            raise ExportError(f"at most {MAX_DATASETS} datasets can be exported at once")
        for dataset in datasets:
            if len(dataset.rows) > MAX_ROWS_PER_DATASET:
                message = f"dataset {dataset.name!r} has more than {MAX_ROWS_PER_DATASET} rows"
                raise ExportError(message)

    def _inside_root(self, target: Path) -> Path:
        """Resolve the target and confirm it names a path strictly inside ``root``.

        Raises:
            ExportError: If the target cannot be resolved, is ``root`` itself, or lies
                outside it.
        """
        try:
            resolved = (self._root / target).resolve()
        except (OSError, RuntimeError, ValueError) as error:
            raise ExportError(f"{target} is not a usable path") from error
        if resolved == self._root or not resolved.is_relative_to(self._root):
            raise ExportError(f"{target} is outside the export folder {self._root}")
        return resolved
