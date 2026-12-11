import logging
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Final
from urllib.parse import urldefrag, urljoin

import requests

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.downloads.download_sites import DownloadSites
from scrapelab.core.downloads.download_tally import DownloadTally
from scrapelab.core.downloads.file_namer import FileNamer
from scrapelab.core.downloads.folder_meter import FolderMeter
from scrapelab.core.errors import (
    DataLimitError,
    DownloadFullError,
    ExportError,
    FetchError,
    NotAFileError,
    RobotsDisallowedError,
    RobotsUnavailableError,
    RunCancelledError,
    ScraperError,
    UrlNotAllowedError,
)
from scrapelab.core.exporters.export_folder import ExportFolder
from scrapelab.core.limits import (
    FILE_DELAY_SECONDS,
    FILE_TIMEOUT_SECONDS,
    MAX_DELAY_SECONDS,
    MAX_DOWNLOAD_BYTES,
    MAX_DOWNLOAD_FILES,
    MAX_DOWNLOADS_FOLDER_BYTES,
    MAX_DOWNLOADS_FOLDER_ENTRIES,
    MAX_FILE_BYTES,
    MAX_PICTURE_SITES,
)
from scrapelab.core.models import (
    FILE_COLUMN,
    PAGE_URL_COLUMN,
    Dataset,
    DatasetKind,
    DownloadResult,
    LogEntry,
    LogLevel,
    RobotsVerdict,
)

ABSOLUTE_ADDRESS: Final[re.Pattern[str]] = re.compile(r"https?://\S", re.IGNORECASE)
UNSAFE_FOLDER_CHARS: Final[re.Pattern[str]] = re.compile(r"[^A-Za-z0-9_-]+")
FOLDER_NAME_EDGES: Final[str] = "-_"
FOLDER_NAME_MAX_CHARS: Final[int] = 40
DEFAULT_FOLDER_NAME: Final[str] = "download"
FOLDER_TIME_FORMAT: Final[str] = "%Y-%m-%d_%H-%M-%S"
MAX_FOLDER_ATTEMPTS: Final[int] = 100
RULE_LINE_SEPARATOR: Final[str] = "; "
SENTENCE_ENDINGS: Final[tuple[str, ...]] = (".", "!", "?")
KILOBYTE: Final[int] = 1_000
MEGABYTE: Final[int] = 1_000_000
GIGABYTE: Final[int] = 1_000_000_000
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class DownloadService:
    """Saves the files behind one column of a dataset, as a bounded and polite loop.

    The site is the one of the page address in the dataset's first row: a ``FileNamer``
    and a ``DownloadSites`` are created for it at the start of each download, and the
    robots gates and fetchers of the sites watch the download's ``CancelFlag``. Files
    come from that site only, with one exception: the pictures of an ``Images`` dataset
    may also come from at most ``MAX_PICTURE_SITES`` other sites, over https, because
    pages usually keep their pictures on a separate image server; each such site has its
    own robots.txt asked first (see ``DownloadSites``). When the robots.txt of another
    site cannot be read, its pictures are skipped and the download goes on.
    The column's cells are read in row order; a blank cell is
    ignored and a relative address is read against its row's page address. Each
    different address, as the policy normalises it, is downloaded once however many
    rows hold it. The addresses the policy refuses (another site, another scheme...)
    are all skipped and counted, and announced together in one log line that names
    the first as an example, so a column of thousands costs one line. Of the others,
    at most ``max_files`` are tried; the rest are skipped, counted and announced in one
    log line.

    Before a download makes its folder, ``root`` as a whole is measured with a
    ``FolderMeter``; when it holds ``max_folder_bytes`` or more, or more than
    ``max_folder_entries`` files and folders, the download ends at once with an error
    that names the folder and the limit, and nothing is requested, not even robots.txt.
    Each download gets a new folder under ``root``, named after the dataset and the
    time, such as ``Images_2026-12-08_14-30-05``, with ``-2``, ``-3``... when that name
    is taken; ``ExportFolder`` keeps it inside ``root`` whatever the dataset is called.
    A folder in which nothing was saved is removed again.

    For each address in turn: Stop ends the loop; ``CrawlObserver.progress`` reports it;
    robots.txt is asked; after the first requested file the service waits
    ``delay_seconds``; the fetcher saves it. One log line says what happened to it:
    saved, with its size; skipped because it redirects to another site, robots.txt
    refuses it or a redirect it leads to, it is a page, or it is larger than
    ``max_file_bytes``; or failed, with the reason in plain words. The loop goes on
    after each of these. It ends early when the user presses Stop (also during a
    file, which then leaves nothing behind), when the next file is within
    ``max_file_bytes`` but would take the bytes written past ``max_total_bytes``, and
    when the robots.txt of the page's own site cannot be read, in which case nothing
    more is requested.

    ``run`` never raises a ``ScraperError``. An error that is not a ``ScraperError`` is
    a programming error: it ends the download with what was saved so far and is
    written with its traceback to Python's ``logging`` (``LOGGER.exception``, logger
    ``scrapelab.core.downloads.download_service``). The last log line of every download
    is its result message.

    Attributes:
        root: Folder every download stays inside.
    """

    def __init__(
        self,
        session: requests.Session,
        root: Path,
        max_files: int = MAX_DOWNLOAD_FILES,
        max_file_bytes: int = MAX_FILE_BYTES,
        max_total_bytes: int = MAX_DOWNLOAD_BYTES,
        delay_seconds: float = FILE_DELAY_SECONDS,
        timeout_seconds: float = FILE_TIMEOUT_SECONDS,
        max_folder_bytes: int = MAX_DOWNLOADS_FOLDER_BYTES,
        max_folder_entries: int = MAX_DOWNLOADS_FOLDER_ENTRIES,
    ) -> None:
        """Keep the session to download with and the folder to save under.

        The limits default to the declared ones; tests pass smaller ones.

        Args:
            session: The HTTP session shared with the rest of the application.
            root: Folder every download stays inside; created when first needed.
            max_files: Most different addresses one download tries, from 1 to
                ``MAX_DOWNLOAD_FILES``.
            max_file_bytes: Most bytes one file may have, from 1 to ``MAX_FILE_BYTES``.
            max_total_bytes: Most bytes one download may write in all, from 1 to
                ``MAX_DOWNLOAD_BYTES``.
            delay_seconds: Pause between two requested files, in seconds, from 0 to
                ``MAX_DELAY_SECONDS``.
            timeout_seconds: Longest time one file request may take in all, in seconds,
                more than 0 and at most ``FILE_TIMEOUT_SECONDS``.
            max_folder_bytes: A download is refused once ``root`` holds this many bytes,
                from 1 to ``MAX_DOWNLOADS_FOLDER_BYTES``.
            max_folder_entries: Most files and folders looked at while ``root`` is
                measured; more counts as full. From 1 to ``MAX_DOWNLOADS_FOLDER_ENTRIES``.

        Raises:
            ValueError: If a limit is out of its range or ``root`` cannot be resolved.
        """
        if not 1 <= max_files <= MAX_DOWNLOAD_FILES:
            raise ValueError(f"max_files must be between 1 and {MAX_DOWNLOAD_FILES}")
        if not 1 <= max_file_bytes <= MAX_FILE_BYTES:
            raise ValueError(f"max_file_bytes must be between 1 and {MAX_FILE_BYTES}")
        if not 1 <= max_total_bytes <= MAX_DOWNLOAD_BYTES:
            raise ValueError(f"max_total_bytes must be between 1 and {MAX_DOWNLOAD_BYTES}")
        if not 0 <= delay_seconds <= MAX_DELAY_SECONDS:
            raise ValueError(f"delay_seconds must be between 0 and {MAX_DELAY_SECONDS}")
        if not (math.isfinite(timeout_seconds) and 0 < timeout_seconds <= FILE_TIMEOUT_SECONDS):
            raise ValueError(f"timeout_seconds must be in (0, {FILE_TIMEOUT_SECONDS}]")
        if not 1 <= max_folder_bytes <= MAX_DOWNLOADS_FOLDER_BYTES:
            message = f"max_folder_bytes must be between 1 and {MAX_DOWNLOADS_FOLDER_BYTES}"
            raise ValueError(message)
        self._session: Final[requests.Session] = session
        self._root: Final[Path] = root
        self._folder_rule: Final[ExportFolder] = ExportFolder(root)
        self._max_files: Final[int] = max_files
        self._max_file_bytes: Final[int] = max_file_bytes
        self._max_total_bytes: Final[int] = max_total_bytes
        self._delay_seconds: Final[float] = delay_seconds
        self._timeout_seconds: Final[float] = timeout_seconds
        self._max_folder_bytes: Final[int] = max_folder_bytes
        self._meter: Final[FolderMeter] = FolderMeter(max_folder_entries)

    @property
    def root(self) -> Path:
        """Folder every download stays inside."""
        return self._root

    def limited(self, max_files: int, max_total_bytes: int) -> "DownloadService":
        """A service like this one, held to smaller limits on files and bytes.

        The window uses it for the automatic fetch of a run's pictures, which may save
        less than a download the user asks for.

        Args:
            max_files: Most different addresses one download of the new service tries,
                from 1 to this service's own ``max_files``.
            max_total_bytes: Most bytes one download of the new service may write in all,
                from 1 to this service's own ``max_total_bytes``.

        Returns:
            A new service on the same session and root, with these two limits and every
            other setting of this one.

        Raises:
            ValueError: If a limit is not within this service's own.
        """
        if not 1 <= max_files <= self._max_files:
            raise ValueError(f"max_files must be between 1 and {self._max_files}")
        if not 1 <= max_total_bytes <= self._max_total_bytes:
            raise ValueError(f"max_total_bytes must be between 1 and {self._max_total_bytes}")
        return DownloadService(
            self._session,
            self._root,
            max_files=max_files,
            max_file_bytes=self._max_file_bytes,
            max_total_bytes=max_total_bytes,
            delay_seconds=self._delay_seconds,
            timeout_seconds=self._timeout_seconds,
            max_folder_bytes=self._max_folder_bytes,
            max_folder_entries=self._meter.max_entries,
        )

    def address_columns(self, dataset: Dataset) -> tuple[str, ...]:
        """Find the columns whose cells are addresses of files to save.

        Args:
            dataset: The dataset to look at.

        Returns:
            The columns, other than the page address, in which at least one cell is an
            absolute http or https address (the scheme in any letter case, surrounding
            whitespace ignored), in the dataset's order.
        """
        found: list[str] = []
        for position, column in enumerate(dataset.columns):
            if column == PAGE_URL_COLUMN:
                continue
            if any(ABSOLUTE_ADDRESS.match(row[position].strip()) for row in dataset.rows):
                found.append(column)
        return tuple(found)

    def run(
        self, dataset: Dataset, column: str, observer: CrawlObserver, cancel: CancelFlag
    ) -> DownloadResult:
        """Save the files of one column and say how it ended.

        Args:
            dataset: The dataset whose files are wanted.
            column: The column that holds the addresses.
            observer: Told about progress and given the log lines.
            cancel: The flag that stops the download.

        Returns:
            The dataset with its file column, the folder and the counts. The folder is
            the download's own when a file was saved, and ``root`` otherwise. No
            ``ScraperError`` is raised; a failure is reported in the message.

        Raises:
            ValueError: If the dataset has no such column, or it is ``page_url``.
        """
        if column not in dataset.columns or column == PAGE_URL_COLUMN:
            raise ValueError(f"{dataset.name} has no column of addresses named {column!r}")
        tally = DownloadTally()
        message = f"Saving the files in column {column} of {dataset.name}."
        self._log(observer, LogLevel.INFO, message)
        position = dataset.columns.index(column)
        level, message = self._guarded(dataset, position, observer, cancel, tally)
        folder = self._kept_folder(tally, observer)
        self._log(observer, level, message)
        return DownloadResult(
            dataset=self._with_files(dataset, tally),
            folder=folder,
            saved=tally.saved,
            skipped=tally.skipped,
            failed=tally.failed,
            cancelled=tally.cancelled,
            message=message,
        )

    def _guarded(
        self,
        dataset: Dataset,
        position: int,
        observer: CrawlObserver,
        cancel: CancelFlag,
        tally: DownloadTally,
    ) -> tuple[LogLevel, str]:
        """Run the download, turning any error into the ending level and message."""
        try:
            return self._download(dataset, position, observer, cancel, tally)
        except ScraperError as error:
            text = f"The download stopped: {error}; {self._saved_part(tally)}"
            return LogLevel.ERROR, self._sentence(text)
        except Exception as error:
            LOGGER.exception("unexpected error while files were saved", exc_info=error)
            text = (
                "The download stopped because of an unexpected error in the program "
                f"({type(error).__name__}); {self._saved_part(tally)}"
            )
            return LogLevel.ERROR, self._sentence(text)

    def _download(
        self,
        dataset: Dataset,
        position: int,
        observer: CrawlObserver,
        cancel: CancelFlag,
        tally: DownloadTally,
    ) -> tuple[LogLevel, str]:
        """Collect the addresses, make the folder and save the files.

        Returns:
            The level and the text of the last log line.
        """
        if not dataset.rows:
            return LogLevel.WARNING, "The dataset has no rows, so there is no file to save."
        try:
            sites = self._sites_of(dataset, cancel)
        except UrlNotAllowedError as error:
            return LogLevel.ERROR, self._sentence(f"The download could not start: {error}")
        refusals = self._collect(dataset, position, sites, tally)
        if not refusals:
            column = dataset.columns[position]
            return LogLevel.WARNING, f"The column {column} holds no address to save."
        self._log(observer, LogLevel.INFO, f"Found {self._addresses(len(refusals))} to save.")
        self._skip_refused(observer, refusals, tally)
        allowed = tuple(address for address, refusal in refusals.items() if not refusal)
        tried = allowed[: self._max_files]
        self._skip_beyond(observer, len(allowed), len(tried), tally)
        if not tried:
            return self._finished(tally)
        full = self._full_folder_message()
        if full:
            return LogLevel.ERROR, full
        try:
            tally.use_folder(self._new_folder(dataset.name))
        except ExportError as error:
            return LogLevel.ERROR, self._sentence(f"No folder could be made for the files: {error}")
        return self._loop(tried, sites, observer, cancel, tally)

    def _sites_of(self, dataset: Dataset, cancel: CancelFlag) -> DownloadSites:
        """The sites a download of this dataset may take files from.

        Raises:
            UrlNotAllowedError: If the page address in the first row is not one a run
                may start at.
        """
        others = MAX_PICTURE_SITES if dataset.kind is DatasetKind.IMAGES else 0
        timeout, max_bytes = self._timeout_seconds, self._max_file_bytes
        page_url = dataset.rows[0][0]
        return DownloadSites(
            self._session, page_url, FileNamer(), cancel, timeout, max_bytes, others
        )

    def _collect(
        self, dataset: Dataset, position: int, sites: DownloadSites, tally: DownloadTally
    ) -> dict[str, str]:
        """Read the column's different addresses in row order and note each row's address.

        Returns:
            Every different address, in the order first seen, mapped to the reason the
            sites refuse it, or to an empty string when it may be requested. An address
            that is accepted is written as the policy of its site normalises it.
        """
        refusals: dict[str, str] = {}
        for row_number, row in enumerate(dataset.rows):
            cell = row[position].strip()
            if not cell:
                continue
            key, refusal = self._address_of(row[0], cell, sites)
            refusals.setdefault(key, refusal)
            tally.add_row(row_number, key)
        return refusals

    def _address_of(self, page_url: str, cell: str, sites: DownloadSites) -> tuple[str, str]:
        """The address a cell stands for, and why the sites refuse it (empty if they do not)."""
        try:
            joined = urldefrag(urljoin(page_url.strip(), cell)).url
        except ValueError:
            return cell, "the address cannot be read"
        try:
            return sites.check(joined), ""
        except UrlNotAllowedError as error:
            return joined, str(error)

    def _skip_refused(
        self, observer: CrawlObserver, refusals: dict[str, str], tally: DownloadTally
    ) -> None:
        """Count every address the policy refuses as skipped, and say so in one log line.

        A column can hold many thousands of addresses of other sites, so they are not
        listed one by one: the line names how many there are and the first as an example.
        """
        refused = [(address, refusal) for address, refusal in refusals.items() if refusal]
        if not refused:
            return
        tally.skip(len(refused))
        address, refusal = refused[0]
        if len(refused) == 1:
            text = f"Skipped 1 address that is not on this site: {address} ({refusal})"
        else:
            text = (
                f"Skipped {len(refused)} addresses that are not on this site, such as "
                f"{address} ({refusal})"
            )
        self._log(observer, LogLevel.WARNING, self._sentence(text))

    def _skip_beyond(
        self, observer: CrawlObserver, allowed: int, tried: int, tally: DownloadTally
    ) -> None:
        """Count the addresses on this site beyond ``max_files`` as skipped, in one log line."""
        if allowed <= tried:
            return
        beyond = allowed - tried
        tally.skip(beyond)
        rest = "1 more is" if beyond == 1 else f"{beyond} more are"
        first = self._addresses(tried)
        message = f"Only the first {first} on this site are tried; {rest} skipped."
        self._log(observer, LogLevel.WARNING, message)

    def _full_folder_message(self) -> str:
        """Measure ``root``; the message that ends the download when it is full, or empty.

        Returns:
            An empty string when ``root`` holds less than ``max_folder_bytes`` in at most
            ``max_folder_entries`` entries; otherwise the message for the user.
        """
        remedy = "Delete the folders you no longer need from it, then try again."
        try:
            held = self._meter.measure(self._root)
        except DataLimitError:
            entries = self._meter.max_entries
            return (
                f"The downloads folder {self._root} is full: it holds more than {entries} "
                f"files and folders, the most it may hold. {remedy}"
            )
        except ExportError as error:
            text = f"The download could not start: the downloads folder cannot be measured: {error}"
            return self._sentence(text)
        if held < self._max_folder_bytes:
            return ""
        return (
            f"The downloads folder {self._root} is full: it holds {self._size(held)}, and a "
            f"download may start only while it holds less than "
            f"{self._size(self._max_folder_bytes)}. {remedy}"
        )

    def _loop(
        self,
        addresses: tuple[str, ...],
        sites: DownloadSites,
        observer: CrawlObserver,
        cancel: CancelFlag,
        tally: DownloadTally,
    ) -> tuple[LogLevel, str]:
        """Save the files one by one, at most ``len(addresses)`` of them.

        Returns:
            The level and the text of the last log line.
        """
        total = len(addresses)
        for number, address in enumerate(addresses, start=1):
            if cancel.is_cancelled:
                return self._stopped(tally)
            observer.progress(number, total)
            try:
                full = self._attempt(address, sites, observer, cancel, tally)
            except RunCancelledError:
                return self._stopped(tally)
            except RobotsUnavailableError as error:
                if sites.is_home(address):
                    text = "The site's robots.txt could not be read, so no file was requested"
                    return LogLevel.ERROR, self._sentence(f"{text}: {error}")
                sites.close(address)
                text = f"Skipped {address} and the other files of its site: {error}"
                self._skip(observer, tally, text)
                full = False
            if full:
                tally.skip(total - number + 1)
                return LogLevel.WARNING, self._full_message(address, tally)
        return self._finished(tally)

    def _attempt(
        self,
        address: str,
        sites: DownloadSites,
        observer: CrawlObserver,
        cancel: CancelFlag,
        tally: DownloadTally,
    ) -> bool:
        """Put one accepted address to its site's robots.txt, wait, then save its file.

        An address on a site that was closed is counted as skipped without a log line.

        Returns:
            True when the file would take the download past ``max_total_bytes``, which
            ends the download; nothing of it is kept then.

        Raises:
            RunCancelledError: If the user stopped the download meanwhile.
            RobotsUnavailableError: If robots.txt cannot be read.
            ScraperError: If the policy refuses an address it accepted before.
        """
        if sites.is_closed(address):
            tally.skip()
            return False
        verdict = sites.robots_for(address).check(address)
        if not verdict.allowed:
            rule = self._rule(verdict)
            self._skip(observer, tally, f"Skipped {address}: robots.txt does not allow it ({rule})")
            return False
        if tally.requested and cancel.wait(self._delay_seconds):
            raise RunCancelledError("the download was stopped between two files")
        tally.mark_requested()
        room = self._max_total_bytes - tally.written_bytes
        try:
            path = sites.fetcher_for(address).fetch(address, self._folder_of(tally), room)
        except DownloadFullError:
            return True
        except DataLimitError as error:
            self._skip(observer, tally, f"Skipped {address}: it is too large ({error})")
            return False
        except ScraperError as error:
            self._unsaved(address, error, observer, tally)
            return False
        size = path.stat().st_size
        tally.save(address, path, size)
        self._log(observer, LogLevel.INFO, f"Saved {address} as {path.name} ({self._size(size)}).")
        return False

    def _unsaved(
        self, address: str, error: ScraperError, observer: CrawlObserver, tally: DownloadTally
    ) -> None:
        """Count and log a file the fetcher did not save, as skipped or failed.

        Raises:
            ScraperError: If the error ends the download instead: Stop or robots.txt that
                cannot be read.
        """
        if isinstance(error, (RunCancelledError, RobotsUnavailableError)):
            raise error
        if isinstance(error, RobotsDisallowedError):
            verdict = error.verdict
            text = (
                f"Skipped {address}: it redirects to {verdict.url}, which the site's "
                f"robots.txt does not allow ({self._rule(verdict)})"
            )
            self._skip(observer, tally, text)
        elif isinstance(error, UrlNotAllowedError):
            self._skip(observer, tally, f"Skipped {address}: it redirects off this site ({error})")
        elif isinstance(error, NotAFileError):
            self._skip(observer, tally, f"Skipped {address}: it is a web page, not a file")
        elif isinstance(error, (FetchError, ExportError)):
            tally.fail()
            message = self._sentence(f"Could not save {address}: {error}")
            self._log(observer, LogLevel.WARNING, message)
        else:
            raise error

    def _skip(self, observer: CrawlObserver, tally: DownloadTally, text: str) -> None:
        """Count one skipped address and log why."""
        tally.skip()
        self._log(observer, LogLevel.WARNING, self._sentence(text))

    def _new_folder(self, dataset_name: str) -> Path:
        """Create the download's own folder inside ``root``.

        Raises:
            ExportError: If no folder can be created inside ``root``.
        """
        stem = UNSAFE_FOLDER_CHARS.sub("-", dataset_name)[:FOLDER_NAME_MAX_CHARS]
        stem = stem.strip(FOLDER_NAME_EDGES) or DEFAULT_FOLDER_NAME
        base = f"{stem}_{self._now().strftime(FOLDER_TIME_FORMAT)}"
        for attempt in range(1, MAX_FOLDER_ATTEMPTS + 1):
            name = base if attempt == 1 else f"{base}-{attempt}"
            target = self._folder_rule.confine(Path(name))
            try:
                target.mkdir(parents=True)
            except FileExistsError:
                continue
            except OSError as error:
                raise ExportError(f"could not create {target}: {error.strerror}") from error
            # A folder created just now may be a link someone slipped in; check it again.
            return self._folder_rule.confine(Path(name))
        raise ExportError(f"{MAX_FOLDER_ATTEMPTS} folders named {base} exist already")

    def _folder_of(self, tally: DownloadTally) -> Path:
        """The download's folder, which exists once the loop runs."""
        folder = tally.folder
        assert folder is not None, "the folder is created before the loop"
        return folder

    def _kept_folder(self, tally: DownloadTally, observer: CrawlObserver) -> Path:
        """Remove the download's folder when nothing was saved, and say which folder to show.

        Returns:
            The download's folder when a file was saved in it, and ``root`` otherwise.
        """
        folder = tally.folder
        if folder is None:
            return self._root
        if tally.saved:
            return folder
        try:
            folder.rmdir()
        except OSError as error:
            message = f"The empty folder {folder} could not be removed: {error.strerror}."
            self._log(observer, LogLevel.WARNING, message)
        return self._root

    def _with_files(self, dataset: Dataset, tally: DownloadTally) -> Dataset:
        """The dataset with one more column holding the path of each row's saved file."""
        column = self._file_column(dataset.columns)
        rows = tuple(
            (*row, tally.cell(row_number)) for row_number, row in enumerate(dataset.rows)
        )
        return Dataset(
            name=dataset.name, kind=dataset.kind, columns=(*dataset.columns, column), rows=rows
        )

    def _file_column(self, columns: tuple[str, ...]) -> str:
        """``file``, or ``file_2``, ``file_3``... when that name is taken."""
        taken = set(columns)
        for number in range(1, len(columns) + 2):
            name = FILE_COLUMN if number == 1 else f"{FILE_COLUMN}_{number}"
            if name not in taken:
                return name
        raise AssertionError("one of len(columns) + 1 names is always free")

    def _stopped(self, tally: DownloadTally) -> tuple[LogLevel, str]:
        """The ending of a download the user stopped."""
        tally.mark_cancelled()
        return LogLevel.WARNING, self._sentence(f"Stopped on request; {self._saved_part(tally)}")

    def _full_message(self, address: str, tally: DownloadTally) -> str:
        """The message for a download that reached ``max_total_bytes``."""
        return self._sentence(
            f"Stopped at {address}: it would take the download past its limit of "
            f"{self._max_total_bytes} bytes; {self._saved_part(tally)}"
        )

    def _finished(self, tally: DownloadTally) -> tuple[LogLevel, str]:
        """The ending of a download that went through every address."""
        level = LogLevel.INFO if tally.saved else LogLevel.WARNING
        text = self._saved_part(tally)
        return level, self._sentence(text[0].upper() + text[1:])

    def _saved_part(self, tally: DownloadTally) -> str:
        """What was saved and left alone, such as ``saved 2 files to C:\\x; 1 skipped``."""
        if tally.saved:
            saved = f"saved {self._files(tally.saved)} to {tally.folder}"
        else:
            saved = "no file was saved"
        counts = [f"{tally.skipped} skipped"] if tally.skipped else []
        if tally.failed:
            counts.append(f"{tally.failed} failed")
        return f"{saved}; {', '.join(counts)}" if counts else saved

    def _rule(self, verdict: RobotsVerdict) -> str:
        """The robots.txt lines behind a verdict, on one line."""
        return verdict.rule.replace("\n", RULE_LINE_SEPARATOR) or "no rule was shown"

    def _log(self, observer: CrawlObserver, level: LogLevel, message: str) -> None:
        """Send one line to the activity log, stamped with the local time."""
        observer.log(LogEntry(self._now(), level, message))

    def _now(self) -> datetime:
        """The current local time, with its time zone."""
        return datetime.now().astimezone()

    def _files(self, count: int) -> str:
        """A number of files in words, such as ``1 file`` or ``3 files``."""
        return f"{count} file" if count == 1 else f"{count} files"

    def _addresses(self, count: int) -> str:
        """A number of different addresses in words."""
        return "1 address" if count == 1 else f"{count} different addresses"

    def _size(self, size: int) -> str:
        """A size in bytes in words, such as ``1 byte``, ``512 bytes`` or ``2.5 MB``."""
        if size >= GIGABYTE:
            return f"{size / GIGABYTE:.1f} GB"
        if size >= MEGABYTE:
            return f"{size / MEGABYTE:.1f} MB"
        if size >= KILOBYTE:
            return f"{size / KILOBYTE:.1f} KB"
        return "1 byte" if size == 1 else f"{size} bytes"

    def _sentence(self, text: str) -> str:
        """End a text with a full stop unless it already ends a sentence."""
        trimmed = text.rstrip()
        return trimmed if trimmed.endswith(SENTENCE_ENDINGS) else f"{trimmed}."
