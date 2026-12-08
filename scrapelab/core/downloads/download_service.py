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
from scrapelab.core.downloads.download_tally import DownloadTally
from scrapelab.core.downloads.file_fetcher import FileFetcher
from scrapelab.core.downloads.file_namer import FileNamer
from scrapelab.core.errors import (
    DataLimitError,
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
    MAX_FILE_BYTES,
)
from scrapelab.core.models import (
    FILE_COLUMN,
    PAGE_URL_COLUMN,
    Dataset,
    DownloadResult,
    LogEntry,
    LogLevel,
    RobotsVerdict,
)
from scrapelab.core.policy.robots_gate import RobotsGate
from scrapelab.core.policy.robots_rule_finder import RobotsRuleFinder
from scrapelab.core.policy.url_policy import UrlPolicy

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
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class DownloadService:
    """Saves the files behind one column of a dataset, as a bounded and polite loop.

    The site is the one of the page address in the dataset's first row: a ``UrlPolicy``,
    ``RobotsRuleFinder``, ``RobotsGate``, ``FileNamer`` and ``FileFetcher`` are created
    for it at the start of each download, and the gate and the fetcher watch the
    download's ``CancelFlag``. The column's cells are read in row order; a blank cell is
    ignored and a relative address is read against its row's page address. Each
    different address, as the policy normalises it, is downloaded once however many
    rows hold it, and at most ``max_files`` of them are tried; the rest are skipped,
    counted and announced in one log line.

    Each download gets a new folder under ``root``, named after the dataset and the
    time, such as ``Images_2026-12-08_14-30-05``, with ``-2``, ``-3``... when that name
    is taken; ``ExportFolder`` keeps it inside ``root`` whatever the dataset is called.
    A folder in which nothing was saved is removed again.

    For each address in turn: Stop ends the loop; ``CrawlObserver.progress`` reports it;
    the policy keeps it to the site; robots.txt is asked; after the first requested
    file the service waits ``delay_seconds``; the fetcher saves it. One log line says
    what happened to it: saved, with its size; skipped because it is on another site,
    redirects there, robots.txt refuses it or a redirect it leads to, it is a page,
    or it is too large; or failed, with the reason in plain words. The loop goes on
    after each of these. It ends early when the user presses Stop (also during a
    file, which then leaves nothing behind), when the next file would take the bytes
    written past ``max_total_bytes``, and when robots.txt cannot be read, in which
    case nothing more is requested.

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
        self._session: Final[requests.Session] = session
        self._root: Final[Path] = root
        self._folder_rule: Final[ExportFolder] = ExportFolder(root)
        self._max_files: Final[int] = max_files
        self._max_file_bytes: Final[int] = max_file_bytes
        self._max_total_bytes: Final[int] = max_total_bytes
        self._delay_seconds: Final[float] = delay_seconds
        self._timeout_seconds: Final[float] = timeout_seconds

    @property
    def root(self) -> Path:
        """Folder every download stays inside."""
        return self._root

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
            policy = UrlPolicy(dataset.rows[0][0])
        except UrlNotAllowedError as error:
            return LogLevel.ERROR, self._sentence(f"The download could not start: {error}")
        refusals = self._collect(dataset, position, policy, tally)
        addresses = tuple(refusals)
        if not addresses:
            column = dataset.columns[position]
            return LogLevel.WARNING, f"The column {column} holds no address to save."
        tried = addresses[: self._max_files]
        self._announce(observer, len(addresses), len(tried), tally)
        try:
            tally.use_folder(self._new_folder(dataset.name))
        except ExportError as error:
            return LogLevel.ERROR, self._sentence(f"No folder could be made for the files: {error}")
        robots = RobotsGate(self._session, policy, RobotsRuleFinder(), cancel)
        namer = FileNamer()
        timeout, max_bytes = self._timeout_seconds, self._max_file_bytes
        fetcher = FileFetcher(self._session, policy, robots, namer, cancel, timeout, max_bytes)
        return self._loop(tried, refusals, robots, fetcher, observer, cancel, tally)

    def _collect(
        self, dataset: Dataset, position: int, policy: UrlPolicy, tally: DownloadTally
    ) -> dict[str, str]:
        """Read the column's different addresses in row order and note each row's address.

        Returns:
            Every different address, in the order first seen, mapped to the reason the
            policy refuses it, or to an empty string when it may be requested. An address
            the policy accepts is written as the policy normalises it.
        """
        refusals: dict[str, str] = {}
        for row_number, row in enumerate(dataset.rows):
            cell = row[position].strip()
            if not cell:
                continue
            key, refusal = self._address_of(row[0], cell, policy)
            refusals.setdefault(key, refusal)
            tally.add_row(row_number, key)
        return refusals

    def _address_of(self, page_url: str, cell: str, policy: UrlPolicy) -> tuple[str, str]:
        """The address a cell stands for, and why the policy refuses it (empty if it does not)."""
        try:
            joined = urldefrag(urljoin(page_url.strip(), cell)).url
        except ValueError:
            return cell, "the address cannot be read"
        try:
            return policy.check(joined), ""
        except UrlNotAllowedError as error:
            return joined, str(error)

    def _announce(
        self, observer: CrawlObserver, found: int, tried: int, tally: DownloadTally
    ) -> None:
        """Log how many addresses were found and count the ones beyond ``max_files``."""
        message = f"Found {self._addresses(found)} to save."
        self._log(observer, LogLevel.INFO, message)
        if found > tried:
            beyond = found - tried
            tally.skip(beyond)
            rest = "1 more is" if beyond == 1 else f"{beyond} more are"
            message = f"Only the first {self._addresses(tried)} are tried; {rest} skipped."
            self._log(observer, LogLevel.WARNING, message)

    def _loop(
        self,
        addresses: tuple[str, ...],
        refusals: dict[str, str],
        robots: RobotsGate,
        fetcher: FileFetcher,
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
            refusal = refusals[address]
            try:
                full = self._attempt(address, refusal, robots, fetcher, observer, cancel, tally)
            except RunCancelledError:
                return self._stopped(tally)
            except RobotsUnavailableError as error:
                text = f"The site's robots.txt could not be read, so no file was requested: {error}"
                return LogLevel.ERROR, self._sentence(text)
            if full:
                tally.skip(total - number + 1)
                return LogLevel.WARNING, self._full_message(address, tally)
        return self._finished(tally)

    def _attempt(
        self,
        address: str,
        refusal: str,
        robots: RobotsGate,
        fetcher: FileFetcher,
        observer: CrawlObserver,
        cancel: CancelFlag,
        tally: DownloadTally,
    ) -> bool:
        """Put one address to the policy and robots.txt, wait, then save its file.

        Returns:
            True when the file would take the download past ``max_total_bytes``, which
            ends the download; nothing of it is kept then.

        Raises:
            RunCancelledError: If the user stopped the download meanwhile.
            RobotsUnavailableError: If robots.txt cannot be read.
            ScraperError: If the policy refuses an address it accepted before.
        """
        if refusal:
            self._skip(observer, tally, f"Skipped {address}: it is not on this site ({refusal})")
            return False
        verdict = robots.check(address)
        if not verdict.allowed:
            rule = self._rule(verdict)
            self._skip(observer, tally, f"Skipped {address}: robots.txt does not allow it ({rule})")
            return False
        if tally.requested and cancel.wait(self._delay_seconds):
            raise RunCancelledError("the download was stopped between two files")
        tally.mark_requested()
        room = self._max_total_bytes - tally.written_bytes
        try:
            path = fetcher.fetch(address, self._folder_of(tally), room)
        except DataLimitError as error:
            if room < self._max_file_bytes:
                return True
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
        if size >= MEGABYTE:
            return f"{size / MEGABYTE:.1f} MB"
        if size >= KILOBYTE:
            return f"{size / KILOBYTE:.1f} KB"
        return "1 byte" if size == 1 else f"{size} bytes"

    def _sentence(self, text: str) -> str:
        """End a text with a full stop unless it already ends a sentence."""
        trimmed = text.rstrip()
        return trimmed if trimmed.endswith(SENTENCE_ENDINGS) else f"{trimmed}."
