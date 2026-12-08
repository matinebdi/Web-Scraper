from pathlib import Path
from typing import Final


class DownloadTally:
    """Keeps the count and the outcome of one download while it goes on.

    ``DownloadService`` creates one per download and writes into it as it works, so
    whatever ends the download, also an unexpected error, the files saved so far and
    the rows they belong to are still known when the result is built. Each address
    is a key: the address as the policy normalised it, or the cell's text when the
    policy refused it.

    Attributes:
        folder: The download's own folder, or None until it is created.
        saved: Files saved.
        skipped: Addresses left alone.
        failed: Addresses that could not be downloaded.
        written_bytes: Bytes written in all.
        requested: Whether a file has been requested yet.
        cancelled: Whether the user stopped the download.
    """

    def __init__(self) -> None:
        """Create a tally of a download that has not started."""
        self._rows: Final[dict[int, str]] = {}
        self._paths: Final[dict[str, Path]] = {}
        self._folder: Path | None = None
        self._skipped: int = 0
        self._failed: int = 0
        self._written_bytes: int = 0
        self._requested: bool = False
        self._cancelled: bool = False

    @property
    def folder(self) -> Path | None:
        """The download's own folder, or None until it is created."""
        return self._folder

    @property
    def saved(self) -> int:
        """Files saved."""
        return len(self._paths)

    @property
    def skipped(self) -> int:
        """Addresses left alone."""
        return self._skipped

    @property
    def failed(self) -> int:
        """Addresses that could not be downloaded."""
        return self._failed

    @property
    def written_bytes(self) -> int:
        """Bytes written in all."""
        return self._written_bytes

    @property
    def requested(self) -> bool:
        """Whether a file has been requested yet."""
        return self._requested

    @property
    def cancelled(self) -> bool:
        """Whether the user stopped the download."""
        return self._cancelled

    def use_folder(self, folder: Path) -> None:
        """Remember the folder the files go into.

        Args:
            folder: The download's own, newly created folder.

        Raises:
            RuntimeError: If a folder was set already.
        """
        if self._folder is not None:
            raise RuntimeError(f"this download already uses {self._folder}")
        self._folder = folder

    def add_row(self, row: int, key: str) -> None:
        """Note which address a row holds.

        Args:
            row: Position of the row in the dataset, from 0.
            key: The address the row's cell stands for.

        Raises:
            ValueError: If ``row`` is negative.
        """
        if row < 0:
            raise ValueError(f"row must not be negative, got {row}")
        self._rows[row] = key

    def save(self, key: str, path: Path, size: int) -> None:
        """Count one saved file.

        Args:
            key: The address it was saved from.
            path: Where it was saved.
            size: Its size in bytes, not negative.

        Raises:
            ValueError: If ``size`` is negative or the address was saved already.
        """
        if size < 0:
            raise ValueError(f"size must not be negative, got {size}")
        if key in self._paths:
            raise ValueError(f"{key} was saved already")
        self._paths[key] = path
        self._written_bytes += size

    def skip(self, count: int = 1) -> None:
        """Count addresses left alone.

        Args:
            count: How many, not negative.

        Raises:
            ValueError: If ``count`` is negative.
        """
        if count < 0:
            raise ValueError(f"count must not be negative, got {count}")
        self._skipped += count

    def fail(self) -> None:
        """Count one address that could not be downloaded."""
        self._failed += 1

    def mark_requested(self) -> None:
        """Note that a file is being requested."""
        self._requested = True

    def mark_cancelled(self) -> None:
        """Note that the user stopped the download."""
        self._cancelled = True

    def cell(self, row: int) -> str:
        """The text for a row's file cell.

        Args:
            row: Position of the row in the dataset, from 0.

        Returns:
            The full path of the file saved from the row's address, or an empty string
            when the row holds no address or its file was not saved.
        """
        key = self._rows.get(row)
        path = None if key is None else self._paths.get(key)
        return "" if path is None else str(path)
