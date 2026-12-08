import logging
import math
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import BinaryIO, Final

import requests
from urllib3.exceptions import HTTPError as TransportError

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.downloads.file_namer import FileNamer
from scrapelab.core.errors import (
    DataLimitError,
    DownloadFullError,
    ExportError,
    FetchError,
    NotAFileError,
    RobotsDisallowedError,
    RunCancelledError,
    ScraperError,
)
from scrapelab.core.limits import (
    FILE_TIMEOUT_SECONDS,
    MAX_FILE_BYTES,
    MAX_REDIRECTS,
    USER_AGENT,
)
from scrapelab.core.policy.robots_gate import RobotsGate
from scrapelab.core.policy.url_policy import UrlPolicy
from scrapelab.core.sources.guarded_adapter import GuardedAdapter
from scrapelab.core.sources.request_failure_wording import RequestFailureWording
from scrapelab.core.sources.request_guard import RequestGuard

REQUEST_HEADERS: Final[Mapping[str, str]] = MappingProxyType({"User-Agent": USER_AGENT})
REDIRECT_STATUSES: Final[frozenset[int]] = frozenset({301, 302, 303, 307, 308})
SUCCESS_STATUSES: Final[range] = range(200, 300)
FIRST_ERROR_STATUS: Final[int] = 400
PAGE_CONTENT_TYPES: Final[frozenset[str]] = frozenset({"text/html", "application/xhtml+xml"})
READ_CHUNK_BYTES: Final[int] = 65_536
TEMPORARY_PREFIX: Final[str] = ".download-"
TEMPORARY_SUFFIX: Final[str] = ".part"
WINDOWS: Final[str] = "nt"
WEB_MARK_STREAM: Final[str] = ":Zone.Identifier"
WEB_MARK_LINES: Final[tuple[str, ...]] = ("[ZoneTransfer]", "ZoneId=3")
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class FileFetcher:
    """Downloads one file to disk under the same rules as a page.

    The address and every redirect hop pass the download's ``UrlPolicy`` and are put to
    its ``RobotsGate`` before they are requested, so a file can never come from another
    site or from a path robots.txt forbids, also by way of a redirect. Redirects are
    followed one hop at a time, at most ``MAX_REDIRECTS``. Each hop has
    ``timeout_seconds`` in all, from sending the request to the last byte written, and
    ends at once when the user presses Stop: a ``RequestGuard`` cuts its connection, as
    for a page.

    An answer whose content type is HTML or XHTML is refused with ``NotAFileError``,
    because a page is scraped, not saved. An HTTP error status is worded by
    ``RequestFailureWording``. A Content-Length over the limit is refused before the
    body is read; the body itself is counted after decoding (gzip and the like), so a
    small compressed answer cannot unpack into more than the limit. A file larger than
    ``max_bytes`` is refused with ``DataLimitError``; a file within ``max_bytes`` that
    does not fit in the room the caller has left is refused with ``DownloadFullError``,
    so the caller can tell the two apart. To tell them apart without a Content-Length,
    the body is read on without being written once it passes the room, until its end
    or until it passes ``max_bytes``.

    The body is written to a temporary file in the target folder (a name starting with
    ``TEMPORARY_PREFIX``, which no saved file has) and renamed to the name the
    ``FileNamer`` gives once it is complete. On every failure, and on Stop, the
    temporary file is removed, so nothing partial is ever left. Every response is
    closed before ``fetch`` returns or raises.

    On Windows a saved file is marked as coming from the Internet, the way a browser
    marks what it downloads (the ``Zone.Identifier`` stream with zone 3), so Windows
    warns before a saved program or document is opened. Only NTFS keeps that mark;
    where it cannot be written the file is kept and the failure is logged.

    The HTTP session belongs to the caller; a ``GuardedAdapter`` is mounted on it for
    http and https unless one is there.

    Attributes:
        timeout_seconds: Longest time one request may take in all, in seconds.
        max_bytes: Most bytes one file may have.
    """

    def __init__(
        self,
        session: requests.Session,
        policy: UrlPolicy,
        robots: RobotsGate,
        namer: FileNamer,
        cancel: CancelFlag,
        timeout_seconds: float = FILE_TIMEOUT_SECONDS,
        max_bytes: int = MAX_FILE_BYTES,
    ) -> None:
        """Create the fetcher for one download.

        Args:
            session: HTTP session reused for every request; owned and closed by the caller.
            policy: The download's policy; checks the address and every redirect hop.
            robots: The download's robots gate; asked before every hop is requested.
            namer: Gives each saved file its name.
            cancel: The download's stop request; watched while a file is downloaded.
            timeout_seconds: Longest time one request may take in all, in seconds,
                each redirect hop on its own. Must be positive and finite.
            max_bytes: Most bytes one file may have, from 1 to ``MAX_FILE_BYTES``.

        Raises:
            ValueError: If ``timeout_seconds`` is not positive and finite, or
                ``max_bytes`` is out of range.
        """
        if not (math.isfinite(timeout_seconds) and timeout_seconds > 0):
            raise ValueError(f"timeout_seconds must be positive and finite, got {timeout_seconds}")
        if not 1 <= max_bytes <= MAX_FILE_BYTES:
            raise ValueError(f"max_bytes must be between 1 and {MAX_FILE_BYTES}, got {max_bytes}")
        GuardedAdapter.install(session)
        self._session: Final[requests.Session] = session
        self._policy: Final[UrlPolicy] = policy
        self._robots: Final[RobotsGate] = robots
        self._namer: Final[FileNamer] = namer
        self._cancel: Final[CancelFlag] = cancel
        self._timeout_seconds: Final[float] = timeout_seconds
        self._max_bytes: Final[int] = max_bytes

    @property
    def timeout_seconds(self) -> float:
        """Longest time one request may take in all, in seconds."""
        return self._timeout_seconds

    @property
    def max_bytes(self) -> int:
        """Most bytes one file may have."""
        return self._max_bytes

    def fetch(self, url: str, folder: Path, room_bytes: int | None = None) -> Path:
        """Save the file at an address in a folder.

        Args:
            url: Absolute address of the file; checked by the policy here.
            folder: Existing folder to save the file in.
            room_bytes: Most bytes this file may have because of a limit on the whole
                download, 0 or more; None means only ``max_bytes`` applies. The smaller
                of the two is the limit.

        Returns:
            The path of the saved file, inside ``folder``.

        Raises:
            ValueError: If ``room_bytes`` is negative.
            UrlNotAllowedError: If the policy refuses the address or a redirect hop; the
                refused address is never requested.
            RobotsDisallowedError: If robots.txt does not allow the address or a
                redirect hop; that address is never requested.
            RobotsUnavailableError: If robots.txt has not been read yet and cannot be read.
            NotAFileError: If the answer is an HTML or XHTML page.
            DownloadFullError: If the declared or received size is within ``max_bytes``
                but over ``room_bytes``.
            DataLimitError: If the declared or the received size is over ``max_bytes``.
            FetchError: If the request fails or cannot connect, takes longer than
                ``timeout_seconds`` in all, the status is an error or not usable, a
                redirect has no target, or there are more than ``MAX_REDIRECTS`` redirects.
            ExportError: If the folder is missing or the file cannot be written.
            RunCancelledError: If the stop request is raised before a hop or meanwhile.
        """
        if room_bytes is not None and room_bytes < 0:
            raise ValueError(f"room_bytes must not be negative, got {room_bytes}")
        if not folder.is_dir():
            raise ExportError(f"the folder {folder} does not exist")
        room = self._max_bytes if room_bytes is None else min(self._max_bytes, room_bytes)
        address = self._policy.check(url)
        for _ in range(MAX_REDIRECTS + 1):
            self._stop_if_cancelled(address)
            self._check_robots(address)
            guard = RequestGuard(self._cancel, self._timeout_seconds)
            with guard, self._request(address, guard) as response:
                if response.status_code not in REDIRECT_STATUSES:
                    return self._save(address, response, guard, folder, room)
                address = self._next_hop(address, response)
        raise FetchError(f"{url} redirects more than {MAX_REDIRECTS} times")

    def _stop_if_cancelled(self, address: str) -> None:
        """Raise when the user stopped the download.

        Raises:
            RunCancelledError: If the stop request is raised.
        """
        if self._cancel.is_cancelled:
            raise RunCancelledError(f"the download was stopped before {address} was requested")

    def _check_robots(self, address: str) -> None:
        """Ask robots.txt about an address before it is requested.

        Raises:
            RobotsDisallowedError: If robots.txt does not allow the address.
            RobotsUnavailableError: If robots.txt cannot be read.
            RunCancelledError: If the download is stopped while robots.txt is read.
        """
        verdict = self._robots.check(address)
        if not verdict.allowed:
            raise RobotsDisallowedError(verdict)

    def _request(self, address: str, guard: RequestGuard) -> requests.Response:
        """Send one GET without following redirects, leaving the body unread.

        Raises:
            FetchError: If the request fails, times out, cannot connect, or its answer
                cannot be read.
            RunCancelledError: If the stop request is raised while the request is under way.
        """
        try:
            return self._session.get(
                address,
                headers=REQUEST_HEADERS,
                timeout=self._timeout_seconds,
                allow_redirects=False,
                stream=True,
            )
        except (requests.RequestException, TransportError, OSError, ValueError) as error:
            raise self._failure(address, guard, error) from error

    def _failure(self, address: str, guard: RequestGuard, error: Exception) -> ScraperError:
        """Turn an error of a request or a read into the project error that explains it."""
        interrupted = self._interruption(address, guard)
        if interrupted is not None:
            return interrupted
        return FetchError(RequestFailureWording.describe(address, error))

    def _interruption(self, address: str, guard: RequestGuard) -> ScraperError | None:
        """The error for a download the user stopped or whose time is up, or None."""
        if self._cancel.is_cancelled:
            return RunCancelledError(f"the download was stopped while {address} was saved")
        if guard.tripped or guard.expired:
            return FetchError(f"{address} took longer than {self._timeout_seconds} s in all")
        return None

    def _stop_if_interrupted(self, address: str, guard: RequestGuard) -> None:
        """Raise when the user stopped the download or the request's time is up.

        Raises:
            RunCancelledError: If the stop request is raised.
            FetchError: If the guard cut the request or its time is up.
        """
        interrupted = self._interruption(address, guard)
        if interrupted is not None:
            raise interrupted

    def _next_hop(self, address: str, response: requests.Response) -> str:
        """Return the address a redirect points to, once the policy accepts it.

        Raises:
            FetchError: If the redirect has no Location header.
            UrlNotAllowedError: If the policy refuses the target.
        """
        location = response.headers.get("Location")
        if not location:
            raise FetchError(f"{address} redirects without a Location header")
        return self._policy.resolve(address, location)

    def _save(
        self,
        address: str,
        response: requests.Response,
        guard: RequestGuard,
        folder: Path,
        room: int,
    ) -> Path:
        """Check a final answer, write its body to a temporary file, then name it.

        ``room`` is the most bytes the file may have, at most ``max_bytes``.

        Returns:
            The path of the saved file.

        Raises:
            ScraperError: As ``fetch`` describes; the temporary file is gone then.
        """
        content_type = self._checked_type(address, response)
        self._check_declared_size(address, response, room)
        temporary = self._temporary(folder)
        try:
            self._copy(address, response, guard, temporary, room)
            target = folder / self._namer.name_for(address, content_type)
            self._rename(temporary, target)
            self._mark_from_web(target)
        finally:
            self._discard(temporary)
        return target

    def _checked_type(self, address: str, response: requests.Response) -> str:
        """Return the answer's content type once its status and type are usable.

        Raises:
            FetchError: If the status is an error or not a success.
            NotAFileError: If the answer is an HTML or XHTML page.
        """
        status = response.status_code
        if status >= FIRST_ERROR_STATUS:
            reason = response.reason or ""
            raise FetchError(RequestFailureWording.describe_status(address, status, reason))
        if status not in SUCCESS_STATUSES:
            raise FetchError(f"{address} answered with unexpected HTTP status {status}")
        content_type = response.headers.get("Content-Type", "")
        if content_type.split(";", 1)[0].strip().lower() in PAGE_CONTENT_TYPES:
            message = f"{address} is a web page, not a file; pages are scraped, not saved"
            raise NotAFileError(message)
        return content_type

    def _check_declared_size(self, address: str, response: requests.Response, room: int) -> None:
        """Refuse a body whose Content-Length is already over ``max_bytes`` or the room.

        Raises:
            DataLimitError: If the declared size is over ``max_bytes``.
            DownloadFullError: If it is within ``max_bytes`` but over ``room``.
        """
        declared = response.headers.get("Content-Length", "")
        if not (declared.isascii() and declared.isdigit()):
            return
        if int(declared) > self._max_bytes:
            message = f"{address} declares {declared} bytes; at most {self._max_bytes} are allowed"
            raise DataLimitError(f"{message} for one file")
        if int(declared) > room:
            message = f"{address} declares {declared} bytes; only {room} are left"
            raise DownloadFullError(message)

    def _check_size(self, address: str, size: int) -> None:
        """Refuse a file over ``max_bytes``.

        Raises:
            DataLimitError: If ``size`` is over ``max_bytes``.
        """
        if size > self._max_bytes:
            message = f"{address} is larger than the {self._max_bytes} bytes allowed for one file"
            raise DataLimitError(message)

    def _temporary(self, folder: Path) -> Path:
        """Create an empty temporary file in the folder and return its path.

        Raises:
            ExportError: If the file cannot be created.
        """
        try:
            handle, name = tempfile.mkstemp(
                suffix=TEMPORARY_SUFFIX, prefix=TEMPORARY_PREFIX, dir=folder
            )
        except OSError as error:
            raise ExportError(f"could not create a file in {folder}: {error.strerror}") from error
        os.close(handle)
        return Path(name)

    def _copy(
        self,
        address: str,
        response: requests.Response,
        guard: RequestGuard,
        temporary: Path,
        room: int,
    ) -> None:
        """Write the decoded body to the temporary file in small steps, within the room.

        Each step reads what has arrived, at most ``READ_CHUNK_BYTES``, so the clock and
        the stop request are looked at between steps; a step that waits too long is cut
        by the guard. Once the body passes ``room`` nothing more is written, but it is
        read on to its end or past ``max_bytes``, to know which of the two it passes.

        Raises:
            DataLimitError: If the body is larger than ``max_bytes``.
            DownloadFullError: If it is within ``max_bytes`` but larger than ``room``.
            FetchError: If the connection fails or the guard's time runs out.
            RunCancelledError: If the stop request is raised meanwhile.
            ExportError: If the file cannot be written.
        """
        received = 0
        with self._open(temporary) as handle:
            # Every step but the last adds at least one byte, so this bound is never reached.
            for _ in range(self._max_bytes + 2):
                self._stop_if_interrupted(address, guard)
                chunk = self._read_chunk(address, response, guard)
                if not chunk:
                    break
                received += len(chunk)
                self._check_size(address, received)
                if received <= room:
                    self._write(handle, chunk, temporary)
        self._stop_if_interrupted(address, guard)
        if received > room:
            raise DownloadFullError(f"{address} has {received} bytes; only {room} are left")

    def _open(self, temporary: Path) -> BinaryIO:
        """Open the temporary file for writing.

        Raises:
            ExportError: If it cannot be opened.
        """
        try:
            return temporary.open("wb")
        except OSError as error:
            raise ExportError(f"could not write {temporary.name}: {error.strerror}") from error

    def _read_chunk(self, address: str, response: requests.Response, guard: RequestGuard) -> bytes:
        """Read the next decoded piece of the body; empty at its end.

        Raises:
            FetchError: If the connection fails or the guard cut it for its time.
            RunCancelledError: If the guard cut it because the stop request was raised.
        """
        try:
            return bytes(response.raw.read1(READ_CHUNK_BYTES, decode_content=True))
        except (TransportError, requests.RequestException, OSError, ValueError) as error:
            raise self._failure(address, guard, error) from error

    def _write(self, handle: BinaryIO, chunk: bytes, temporary: Path) -> None:
        """Write one piece to the temporary file.

        Raises:
            ExportError: If the disk refuses it.
        """
        try:
            handle.write(chunk)
        except OSError as error:
            raise ExportError(f"could not write {temporary.name}: {error.strerror}") from error

    def _rename(self, temporary: Path, target: Path) -> None:
        """Give the complete file its name.

        Raises:
            ExportError: If a file of that name exists or the rename is refused.
        """
        if target.exists():
            raise ExportError(f"{target.name} exists already in {target.parent}")
        try:
            temporary.rename(target)
        except OSError as error:
            raise ExportError(f"could not name the file {target.name}: {error.strerror}") from error

    def _mark_from_web(self, target: Path) -> None:
        """Mark a saved file as coming from the Internet; a failure is only logged.

        Nothing is done on a system other than Windows, which has no such mark.
        """
        if os.name != WINDOWS:
            return
        stream = Path(f"{target}{WEB_MARK_STREAM}")
        try:
            with stream.open("w", encoding="ascii", newline="") as handle:
                handle.writelines(f"{line}{os.linesep}" for line in WEB_MARK_LINES)
        except OSError as error:
            LOGGER.warning("%s could not be marked as downloaded: %s", target, error)

    def _discard(self, temporary: Path) -> None:
        """Remove the temporary file if it is still there; a failure is only logged."""
        try:
            temporary.unlink(missing_ok=True)
        except OSError as error:
            LOGGER.warning("the temporary file %s could not be removed: %s", temporary, error)
