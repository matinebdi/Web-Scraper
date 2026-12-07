import json
import logging
import math
import os
import tempfile
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Final

from scrapelab.core.errors import StorageError
from scrapelab.core.limits import MAX_HISTORY_RECORDS
from scrapelab.core.models import RunRecord, RunStatus

HISTORY_FORMAT_VERSION: Final[int] = 1
VERSION_KEY: Final[str] = "version"
RUNS_KEY: Final[str] = "runs"
HISTORY_KEYS: Final[frozenset[str]] = frozenset({VERSION_KEY, RUNS_KEY})
RECORD_KEYS: Final[frozenset[str]] = frozenset(
    {"started_at", "start_url", "status", "pages_scraped", "row_count", "duration_seconds"}
)
MAX_HISTORY_FILE_BYTES: Final[int] = 8_000_000
TEMPORARY_SUFFIX: Final[str] = ".tmp"
JSON_INDENT: Final[int] = 2
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class HistoryStore:
    """Keeps the last ``MAX_HISTORY_RECORDS`` runs in one JSON file.

    The file is UTF-8 JSON of the form ``{"version": 1, "runs": [...]}``, oldest run first.
    Times are stored as ISO 8601 text and read back exactly, time zone included. The file is
    replaced atomically on every change. A missing file means no history; a damaged file is
    reported, never silently overwritten.
    """

    def __init__(self, file: Path, max_records: int = MAX_HISTORY_RECORDS) -> None:
        """Create a store; the file and its folder are created on the first ``add``.

        Args:
            file: The history file.
            max_records: Most runs kept, at least 1; older runs are dropped first.

        Raises:
            ValueError: If ``max_records`` is below 1.
        """
        if max_records < 1:
            raise ValueError(f"max_records must be at least 1, got {max_records}")
        self._file: Final[Path] = file
        self._max_records: Final[int] = max_records

    def add(self, record: RunRecord) -> None:
        """Append one run, dropping the oldest runs past the limit.

        Args:
            record: The run to remember.

        Raises:
            StorageError: If the existing file is damaged, or the file cannot be written.
        """
        runs = self._read_runs()
        runs.append(record)
        kept = runs[-self._max_records :]
        document = {
            VERSION_KEY: HISTORY_FORMAT_VERSION,
            RUNS_KEY: [self._encode(run) for run in kept],
        }
        try:
            text = json.dumps(document, indent=JSON_INDENT, ensure_ascii=False, allow_nan=False)
            data = (text + "\n").encode("utf-8")
        except ValueError as error:
            raise StorageError("the run history cannot be written as JSON") from error
        if len(data) > MAX_HISTORY_FILE_BYTES:
            message = f"the run history would be larger than {MAX_HISTORY_FILE_BYTES} bytes"
            raise StorageError(message)
        self._write_atomically(data)

    def records(self) -> tuple[RunRecord, ...]:
        """List the remembered runs.

        Returns:
            The runs, newest first; empty when nothing has been recorded yet.

        Raises:
            StorageError: If the file cannot be read or is damaged.
        """
        return tuple(reversed(self._read_runs()))

    def clear(self) -> None:
        """Forget every run by removing the history file.

        Raises:
            StorageError: If the file exists but cannot be removed.
        """
        try:
            self._file.unlink(missing_ok=True)
        except OSError as error:
            raise StorageError(f"the run history {self._file} could not be cleared") from error

    def _read_runs(self) -> list[RunRecord]:
        """Read the remembered runs, oldest first, at most ``max_records`` of them.

        Raises:
            StorageError: If the file cannot be read or is damaged.
        """
        raw = self._read_file()
        if raw is None:
            return []
        try:
            document: object = json.loads(raw.decode("utf-8-sig"))
        except (ValueError, RecursionError) as error:
            raise StorageError(f"the run history {self._file} is not valid JSON") from error
        if not isinstance(document, dict) or set(document) != HISTORY_KEYS:
            raise StorageError(f"the run history {self._file} must hold exactly version and runs")
        version = document[VERSION_KEY]
        is_whole = isinstance(version, int) and not isinstance(version, bool)
        if not is_whole or version != HISTORY_FORMAT_VERSION:
            raise StorageError(f"the run history has an unknown format version {version!r}")
        runs = document[RUNS_KEY]
        if not isinstance(runs, list):
            raise StorageError("the runs of the run history must be a list")
        if len(runs) > self._max_records:
            count = len(runs)
            LOGGER.warning("history holds %d runs; keeping the newest %d", count, self._max_records)
        newest = runs[-self._max_records :]
        return [self._decode(item, f"run {index}") for index, item in enumerate(newest)]

    def _read_file(self) -> bytes | None:
        """Read the raw file, at most ``MAX_HISTORY_FILE_BYTES``, or None when it is missing.

        Raises:
            StorageError: If the file cannot be read or is too large.
        """
        try:
            if not self._file.exists():
                return None
            with self._file.open("rb") as handle:
                raw = handle.read(MAX_HISTORY_FILE_BYTES + 1)
        except OSError as error:
            raise StorageError(f"the run history {self._file} could not be read") from error
        if len(raw) > MAX_HISTORY_FILE_BYTES:
            raise StorageError(f"the run history is larger than {MAX_HISTORY_FILE_BYTES} bytes")
        return raw

    def _encode(self, record: RunRecord) -> dict[str, object]:
        """Turn one run into values ``json`` can write."""
        return {
            "started_at": record.started_at.isoformat(),
            "start_url": record.start_url,
            "status": record.status.value,
            "pages_scraped": record.pages_scraped,
            "row_count": record.row_count,
            "duration_seconds": record.duration_seconds,
        }

    def _decode(self, item: object, where: str) -> RunRecord:
        """Rebuild one run from values read from the file.

        Raises:
            StorageError: If a key is missing or extra, a value has the wrong type, or the
                run breaks its own invariants.
        """
        if not isinstance(item, Mapping) or set(item) != RECORD_KEYS:
            raise StorageError(f"{where} of the run history does not have the run keys")
        try:
            return RunRecord(
                started_at=datetime.fromisoformat(self._text(item["started_at"], where)),
                start_url=self._text(item["start_url"], where),
                status=RunStatus(self._text(item["status"], where)),
                pages_scraped=self._whole_number(item["pages_scraped"], where),
                row_count=self._whole_number(item["row_count"], where),
                duration_seconds=self._seconds(item["duration_seconds"], where),
            )
        except ValueError as error:
            raise StorageError(f"{where} of the run history is not valid: {error}") from error

    def _text(self, value: object, where: str) -> str:
        """Return a value that must be a string.

        Raises:
            StorageError: If the value is not a string.
        """
        if not isinstance(value, str):
            raise StorageError(f"{where} has {type(value).__name__} where text belongs")
        return value

    def _whole_number(self, value: object, where: str) -> int:
        """Return a value that must be an integer; ``true`` and ``false`` are refused.

        Raises:
            StorageError: If the value is a boolean or not an integer.
        """
        if isinstance(value, bool) or not isinstance(value, int):
            raise StorageError(f"{where} has {type(value).__name__} where a count belongs")
        return value

    def _seconds(self, value: object, where: str) -> float:
        """Return a value that must be a finite number; ``true`` and ``false`` are refused.

        Raises:
            StorageError: If the value is a boolean, not a number, or not finite.
        """
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise StorageError(f"{where} has {type(value).__name__} where seconds belong")
        try:
            seconds = float(value)
        except OverflowError as error:
            raise StorageError(f"{where} has a duration too large to read") from error
        if not math.isfinite(seconds):
            raise StorageError(f"{where} has a duration that is not finite")
        return seconds

    def _write_atomically(self, data: bytes) -> None:
        """Write the file in full under a temporary name, then move it over the old one.

        Raises:
            StorageError: If the folder cannot be created or the file cannot be written.
        """
        folder = self._file.parent
        try:
            folder.mkdir(parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(
                dir=folder, prefix=f".{self._file.name}.", suffix=TEMPORARY_SUFFIX
            )
        except OSError as error:
            raise StorageError(f"the history folder {folder} cannot be written") from error
        temporary_path = Path(temporary)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, self._file)
        except OSError as error:
            self._discard(temporary_path)
            raise StorageError(f"the run history {self._file} could not be written") from error

    def _discard(self, temporary_path: Path) -> None:
        """Remove a temporary file left by a failed write, logging when that fails too."""
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError as error:
            LOGGER.warning("could not remove temporary file %s: %s", temporary_path, error)
