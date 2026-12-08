from datetime import datetime
from pathlib import Path
from typing import Final

import requests
from PySide6.QtGui import QColor, QImage

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.downloads.download_service import DownloadService
from scrapelab.core.limits import MAX_DOWNLOAD_BYTES, MAX_DOWNLOAD_FILES
from scrapelab.core.models import (
    FILE_COLUMN,
    PAGE_URL_COLUMN,
    Dataset,
    DownloadResult,
    LogEntry,
    LogLevel,
)

WEB_PREFIXES: Final[tuple[str, ...]] = ("http://", "https://")
HOLD_SECONDS: Final[float] = 30.0
DOWNLOAD_BUG_TEXT: Final[str] = "a bug in the download"
FOLDER_NAME: Final[str] = "download-1"
SAVED_LINE: Final[str] = "Saved {address}"
SAVED_MESSAGE: Final[str] = "Saved {saved} of {count} files to {folder}."
STOPPED_MESSAGE: Final[str] = "Stopped after saving {saved} of {count} files to {folder}."
NONE_SAVED_MESSAGE: Final[str] = "None of the {count} files could be saved."
SECOND_FILE_COLUMN: Final[str] = f"{FILE_COLUMN}_2"
PICTURE_NAME: Final[str] = "picture-{number}.png"
PICTURE_WIDTH: Final[int] = 120
PICTURE_HEIGHT: Final[int] = 80
PICTURE_HUE_STEP: Final[int] = 47
MAX_HUE: Final[int] = 360
PICTURE_SATURATION: Final[int] = 160
PICTURE_VALUE: Final[int] = 200


class FakeDownloadService(DownloadService):
    """A download service that writes nothing and contacts no one, for the window's tests.

    ``address_columns`` answers as the real service is documented to: every column other
    than the page address with at least one http or https cell. ``run`` reports one
    progress call and one log line for each different address of the column, then, when
    ``hold`` is set, waits for the cancel flag, and returns a result whose dataset has
    the ``file`` column, with a made-up path under ``root`` for each saved address. When
    ``pictures`` is set, each saved address is instead written as a small real PNG under
    ``root``, a different colour each, and its path is the one given.

    ``limited`` gives another fake on the same session and root with smaller limits,
    which records each request for it. Such a limited fake answers every call of ``run``
    through the fake it came from, so the settings below are read from, and the calls
    recorded in, that first fake; ``limits_used`` tells which limits each call ran with.

    Attributes:
        hold: Whether ``run`` waits, after its reports, until it is stopped (at most
            ``HOLD_SECONDS``), so a test can look at a download that is going on.
        saved: How many files the result says were saved; ``None`` means every address.
        failures_left: How many of the next calls of ``run`` raise a ``KeyError``, like a
            programming error escaping the real service.
        pictures: Whether ``run`` writes a real PNG for each saved address.
        calls: The dataset name and column of every call of ``run``, in order.
        limits_used: The most files and the most bytes in all of the service that
            answered each call of ``run``, in the same order as ``calls``.
        limit_requests: The most files and the most bytes asked of every call of
            ``limited``, in order.
        files_limit: The most files this fake was made with.
        bytes_limit: The most bytes in all this fake was made with.
        column_questions: How many times ``address_columns`` was asked.
    """

    def __init__(
        self,
        session: requests.Session,
        root: Path,
        max_files: int = MAX_DOWNLOAD_FILES,
        max_total_bytes: int = MAX_DOWNLOAD_BYTES,
        origin: "FakeDownloadService | None" = None,
    ) -> None:
        """Create a service that has not been asked anything yet.

        Args:
            session: Passed on to the real class; never used.
            root: The folder the made-up paths are under; nothing is written there unless
                ``pictures`` is set.
            max_files: The most files, checked and kept by the real class.
            max_total_bytes: The most bytes in all, checked and kept by the real class.
            origin: The fake ``limited`` was called on, which answers every call of
                ``run``; ``None`` for a fake made by a test.

        Raises:
            ValueError: If a limit is out of the real class's range.
        """
        super().__init__(session, root, max_files=max_files, max_total_bytes=max_total_bytes)
        self._given_session: Final[requests.Session] = session
        self._origin: Final[FakeDownloadService | None] = origin
        self.files_limit: Final[int] = max_files
        self.bytes_limit: Final[int] = max_total_bytes
        self.hold: bool = False
        self.saved: int | None = None
        self.failures_left: int = 0
        self.pictures: bool = False
        self.calls: list[tuple[str, str]] = []
        self.limits_used: list[tuple[int, int]] = []
        self.limit_requests: list[tuple[int, int]] = []
        self.column_questions: int = 0

    def limited(self, max_files: int, max_total_bytes: int) -> "FakeDownloadService":
        """Give a fake on the same session and root with smaller limits, as the real one does.

        Args:
            max_files: The most files of the new fake, at most this fake's.
            max_total_bytes: The most bytes in all of the new fake, at most this fake's.

        Returns:
            The new fake, which answers ``run`` through this one.

        Raises:
            ValueError: If a value is above this fake's own limit or below 1.
        """
        if max_files > self.files_limit or max_total_bytes > self.bytes_limit:
            raise ValueError("a limited service cannot have larger limits than its own")
        self.limit_requests.append((max_files, max_total_bytes))
        return FakeDownloadService(self._given_session, self.root, max_files, max_total_bytes, self)

    def address_columns(self, dataset: Dataset) -> tuple[str, ...]:
        """Find the columns, other than the page address, holding a web address.

        Args:
            dataset: The dataset to look at.

        Returns:
            The columns in the dataset's order.
        """
        self.column_questions += 1
        found: list[str] = []
        for index, column in enumerate(dataset.columns):
            cells = (row[index] for row in dataset.rows)
            if column != PAGE_URL_COLUMN and any(cell.startswith(WEB_PREFIXES) for cell in cells):
                found.append(column)
        return tuple(found)

    def run(
        self, dataset: Dataset, column: str, observer: CrawlObserver, cancel: CancelFlag
    ) -> DownloadResult:
        """Report the column's addresses as saved and give the dataset with its file column.

        A fake made by ``limited`` hands the call to the fake it came from, with its own
        limits.

        Args:
            dataset: The dataset whose files are wanted.
            column: The column holding the addresses.
            observer: Given one progress call and one log line per address.
            cancel: Ends the wait when ``hold`` is set; the result says it was stopped.

        Returns:
            The prepared result.

        Raises:
            KeyError: While ``failures_left`` is above zero.
            ValueError: If the dataset has no such column.
        """
        limits = (self.files_limit, self.bytes_limit)
        if self._origin is not None:
            return self._origin.answer(dataset, column, observer, cancel, limits)
        return self.answer(dataset, column, observer, cancel, limits)

    def answer(
        self,
        dataset: Dataset,
        column: str,
        observer: CrawlObserver,
        cancel: CancelFlag,
        limits: tuple[int, int],
    ) -> DownloadResult:
        """Answer one call of ``run``, of this fake or of one ``limited`` made from it.

        Args:
            dataset: The dataset whose files are wanted.
            column: The column holding the addresses.
            observer: Given one progress call and one log line per address.
            cancel: Ends the wait when ``hold`` is set; the result says it was stopped.
            limits: The most files and the most bytes of the fake that was called.

        Returns:
            The prepared result.

        Raises:
            KeyError: While ``failures_left`` is above zero.
            ValueError: If the dataset has no such column.
        """
        self.calls.append((dataset.name, column))
        self.limits_used.append(limits)
        if self.failures_left > 0:
            self.failures_left -= 1
            raise KeyError(DOWNLOAD_BUG_TEXT)
        index = dataset.columns.index(column)
        cells = (row[index] for row in dataset.rows)
        addresses = tuple(dict.fromkeys(cell for cell in cells if cell.startswith(WEB_PREFIXES)))
        for number, address in enumerate(addresses, start=1):
            observer.progress(number, len(addresses))
            observer.log(LogEntry(self._now(), LogLevel.INFO, SAVED_LINE.format(address=address)))
        if self.hold:
            cancel.wait(HOLD_SECONDS)
        return self._result(dataset, index, addresses, cancel.is_cancelled)

    def _result(
        self, dataset: Dataset, index: int, addresses: tuple[str, ...], cancelled: bool
    ) -> DownloadResult:
        """Build the result: the dataset with a path for each saved address, and the counts."""
        folder = self.root / FOLDER_NAME
        saved = len(addresses) if self.saved is None else self.saved
        paths = {
            address: self._file(folder, number)
            for number, address in enumerate(addresses[:saved], start=1)
        }
        name = FILE_COLUMN if FILE_COLUMN not in dataset.columns else SECOND_FILE_COLUMN
        rows = tuple(row + (paths.get(row[index], ""),) for row in dataset.rows)
        with_files = Dataset(dataset.name, dataset.kind, dataset.columns + (name,), rows)
        count = len(addresses)
        if cancelled:
            message = STOPPED_MESSAGE.format(saved=saved, count=count, folder=folder)
        elif saved == 0:
            message = NONE_SAVED_MESSAGE.format(count=count)
        else:
            message = SAVED_MESSAGE.format(saved=saved, count=count, folder=folder)
        return DownloadResult(with_files, folder, saved, 0, count - saved, cancelled, message)

    def _file(self, folder: Path, number: int) -> str:
        """The path given for one saved address: a made-up one, or a real PNG when ``pictures``."""
        if not self.pictures:
            return str(folder / f"file-{number}.bin")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / PICTURE_NAME.format(number=number)
        image = QImage(PICTURE_WIDTH, PICTURE_HEIGHT, QImage.Format.Format_RGB32)
        hue = (number * PICTURE_HUE_STEP) % MAX_HUE
        image.fill(QColor.fromHsv(hue, PICTURE_SATURATION, PICTURE_VALUE))
        if not image.save(str(path)):
            raise OSError(f"the test picture {path} could not be written")
        return str(path)

    @staticmethod
    def _now() -> datetime:
        """The current local time, with its time zone."""
        return datetime.now().astimezone()
