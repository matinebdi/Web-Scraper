import errno
import logging
import sqlite3
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Final

from scrapelab.core.errors import ExportError
from scrapelab.core.models import Dataset

DISK_FULL_ERRORS: Final[frozenset[int]] = frozenset({errno.ENOSPC, errno.EDQUOT})
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class Exporter(ABC):
    """Base class for how datasets are written to disk in one format.

    It also words a failed write the same way for every format (``_write_failure``):
    one plain phrase for the user, with the technical detail in Python's ``logging``
    at ``DEBUG`` level (logger ``scrapelab.core.exporters.exporter``).
    """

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

    def _write_failure(self, path: Path, error: Exception) -> ExportError:
        """Word why a file could not be written, in plain words.

        Args:
            path: The file that could not be written.
            error: What writing it raised.

        Returns:
            The error to raise, such as ``could not write C:\\out\\a.csv: access was
            denied; the file may be open in another program``.
        """
        LOGGER.debug("writing %s failed", path, exc_info=error)
        if isinstance(error, PermissionError):
            reason = "access was denied; the file may be open in another program"
        elif isinstance(error, IsADirectoryError):
            reason = "a folder has that name"
        elif isinstance(error, (FileNotFoundError, NotADirectoryError)):
            reason = "its folder does not exist"
        elif isinstance(error, OSError) and error.errno in DISK_FULL_ERRORS:
            reason = "the disk is full"
        elif isinstance(error, sqlite3.Error):
            reason = "the database could not be written; it may be in use or not a database"
        elif isinstance(error, UnicodeError):
            reason = "a cell holds characters the file cannot store"
        else:
            reason = "the file could not be written"
        return ExportError(f"could not write {path}: {reason}")
