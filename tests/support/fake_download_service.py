from datetime import datetime
from pathlib import Path
from typing import Final

import requests
from PySide6.QtGui import QColor, QImage

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.downloads.download_service import DownloadService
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

    Attributes:
        hold: Whether ``run`` waits, after its reports, until it is stopped (at most
            ``HOLD_SECONDS``), so a test can look at a download that is going on.
        saved: How many files the result says were saved; ``None`` means every address.
        failures_left: How many of the next calls of ``run`` raise a ``KeyError``, like a
            programming error escaping the real service.
        pictures: Whether ``run`` writes a real PNG for each saved address.
        calls: The dataset name and column of every call of ``run``, in order.
        column_questions: How many times ``address_columns`` was asked.
    """

    def __init__(self, session: requests.Session, root: Path) -> None:
        """Create a service that has not been asked anything yet.

        Args:
            session: Passed on to the real class; never used.
            root: The folder the made-up paths are under; nothing is written there unless
                ``pictures`` is set.
        """
        super().__init__(session, root)
        self.hold: bool = False
        self.saved: int | None = None
        self.failures_left: int = 0
        self.pictures: bool = False
        self.calls: list[tuple[str, str]] = []
        self.column_questions: int = 0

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
        self.calls.append((dataset.name, column))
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
