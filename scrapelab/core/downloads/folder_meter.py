import os
import stat
from collections.abc import Iterator
from pathlib import Path
from typing import Final

from scrapelab.core.errors import DataLimitError, ExportError
from scrapelab.core.limits import MAX_DOWNLOADS_FOLDER_ENTRIES

NO_ATTRIBUTES: Final[int] = 0


class FolderMeter:
    """Measures how many bytes the files in a folder and all its subfolders hold.

    The walk keeps a list of folders still to open instead of calling itself, and looks
    at no more than ``max_entries`` entries, files and folders together; a folder with
    more is not measured further. A link or junction is counted as an entry but never
    followed and adds no size, so the walk cannot leave the folder or go round in a
    circle. A folder that does not exist holds nothing.

    Attributes:
        max_entries: Most entries one measurement looks at.
    """

    def __init__(self, max_entries: int = MAX_DOWNLOADS_FOLDER_ENTRIES) -> None:
        """Create a meter.

        Args:
            max_entries: Most entries one measurement looks at, from 1 to
                ``MAX_DOWNLOADS_FOLDER_ENTRIES``; tests pass a smaller number.

        Raises:
            ValueError: If ``max_entries`` is out of range.
        """
        if not 1 <= max_entries <= MAX_DOWNLOADS_FOLDER_ENTRIES:
            message = f"max_entries must be between 1 and {MAX_DOWNLOADS_FOLDER_ENTRIES}"
            raise ValueError(f"{message}, got {max_entries}")
        self._max_entries: Final[int] = max_entries

    @property
    def max_entries(self) -> int:
        """Most entries one measurement looks at."""
        return self._max_entries

    def measure(self, root: Path) -> int:
        """Add up the sizes of the files inside a folder.

        Args:
            root: The folder to measure; a missing one holds 0 bytes.

        Returns:
            The bytes of every file inside ``root`` and its subfolders, links not followed.

        Raises:
            DataLimitError: If the folder holds more than ``max_entries`` entries.
            ExportError: If the folder or one of its subfolders cannot be read.
        """
        if not root.exists():
            return 0
        pending: list[Path] = [root]
        seen = 0
        total = 0
        # Every folder opened after the first is one of the entries counted, so at most
        # max_entries + 1 folders are opened before the count is passed.
        for _ in range(self._max_entries + 2):
            if not pending:
                return total
            seen, size = self._list(pending.pop(), pending, seen)
            total += size
        raise AssertionError("the entry count ends the walk first")

    def _list(self, folder: Path, pending: list[Path], seen: int) -> tuple[int, int]:
        """Look at the entries of one folder, queueing its subfolders.

        Args:
            folder: The folder to list.
            pending: Folders still to open; each plain subfolder is added to it.
            seen: Entries looked at before this folder.

        Returns:
            The entries looked at so far, this folder's included, and the bytes of the
            files directly in it.

        Raises:
            DataLimitError: If more than ``max_entries`` entries are looked at.
            ExportError: If the folder cannot be read.
        """
        try:
            with os.scandir(folder) as entries:
                return self._add_up(folder, entries, pending, seen)
        except OSError as error:
            raise ExportError(f"could not look inside {folder}: {error.strerror}") from error

    def _add_up(
        self, folder: Path, entries: Iterator[os.DirEntry[str]], pending: list[Path], seen: int
    ) -> tuple[int, int]:
        """Count the entries of one open folder and add up the sizes of its files.

        Returns:
            The entries looked at so far and the bytes of the files among these entries.

        Raises:
            DataLimitError: If more than ``max_entries`` entries are looked at.
            OSError: If an entry cannot be looked at.
        """
        size = 0
        for entry in entries:
            seen += 1
            if seen > self._max_entries:
                raise DataLimitError(f"{folder} holds more than {self._max_entries} entries")
            size += self._entry_size(entry, pending)
        return seen, size

    def _entry_size(self, entry: os.DirEntry[str], pending: list[Path]) -> int:
        """The size of a plain file; a plain folder is queued; a link adds nothing.

        Raises:
            OSError: If the entry cannot be looked at.
        """
        info = entry.stat(follow_symlinks=False)
        attributes = getattr(info, "st_file_attributes", NO_ATTRIBUTES)
        if entry.is_symlink() or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return 0
        if stat.S_ISDIR(info.st_mode):
            pending.append(Path(entry.path))
            return 0
        return info.st_size if stat.S_ISREG(info.st_mode) else 0
