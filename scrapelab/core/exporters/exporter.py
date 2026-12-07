from abc import ABC, abstractmethod
from pathlib import Path

from scrapelab.core.models import Dataset


class Exporter(ABC):
    """Base class for how datasets are written to disk in one format."""

    @abstractmethod
    def export(self, datasets: tuple[Dataset, ...], target: Path) -> tuple[Path, ...]:
        """Write the datasets.

        Args:
            datasets: The datasets to write, in the order they are shown.
            target: File to write, or the base name of the files when the format needs one
                file per dataset. Already confirmed to be inside the export folder.

        Returns:
            Every file created, in the order they were written.

        Raises:
            ExportError: If a file cannot be written.
        """
