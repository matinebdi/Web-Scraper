import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Final

import pytest
from scrapelab.core.errors import StorageError
from scrapelab.core.limits import MAX_HISTORY_RECORDS
from scrapelab.core.models import RunRecord, RunStatus
from scrapelab.core.storage.history_store import MAX_HISTORY_FILE_BYTES, HistoryStore

START_TIME: Final[datetime] = datetime(2026, 1, 5, 9, 30, 15, 123456, tzinfo=UTC)
PAGE_URL: Final[str] = "https://books.example.com/catalogue/page-1.html"
VALID_RUN: Final[str] = (
    '{"started_at": "2026-01-05T09:30:00+00:00", "start_url": "https://e.com/",'
    ' "status": "completed", "pages_scraped": 1, "row_count": 2, "duration_seconds": 3.5}'
)


class TestHistoryStoreRecords:
    """Checks adding, ordering and clearing runs."""

    def _record(self, minute: int, status: RunStatus = RunStatus.COMPLETED) -> RunRecord:
        """Return a run that started the given number of minutes after ``START_TIME``."""
        started = START_TIME + timedelta(minutes=minute)
        return RunRecord(started, f"{PAGE_URL}?run={minute}", status, 3, 42, 7.25)

    def test_missing_file_means_no_history(self, tmp_path: Path) -> None:
        """Before the first run there is nothing to list."""
        assert HistoryStore(tmp_path / "history.json").records() == ()

    def test_records_are_newest_first(self, tmp_path: Path) -> None:
        """The last run added is listed first."""
        store = HistoryStore(tmp_path / "history.json")
        first, second, third = self._record(0), self._record(1, RunStatus.FAILED), self._record(2)
        for record in (first, second, third):
            store.add(record)
        assert store.records() == (third, second, first)

    def test_records_survive_a_new_store(self, tmp_path: Path) -> None:
        """Runs are kept on disk, not only in memory."""
        file = tmp_path / "history.json"
        HistoryStore(file).add(self._record(0))
        assert HistoryStore(file).records() == (self._record(0),)

    def test_parent_folder_is_created(self, tmp_path: Path) -> None:
        """Adding a run creates the missing folders of the history file."""
        file = tmp_path / "app" / "data" / "history.json"
        HistoryStore(file).add(self._record(0))
        assert file.is_file()
        assert sorted(entry.name for entry in file.parent.iterdir()) == ["history.json"]

    def test_clear_forgets_every_run(self, tmp_path: Path) -> None:
        """After clearing, the history is empty and can grow again."""
        store = HistoryStore(tmp_path / "history.json")
        store.add(self._record(0))
        store.clear()
        assert store.records() == ()
        store.add(self._record(1))
        assert store.records() == (self._record(1),)

    def test_clear_without_a_file_is_allowed(self, tmp_path: Path) -> None:
        """Clearing an empty history does nothing and raises nothing."""
        store = HistoryStore(tmp_path / "history.json")
        store.clear()
        assert store.records() == ()

    def test_file_is_readable_utf8_json(self, tmp_path: Path) -> None:
        """The file is indented UTF-8 JSON holding the version and the runs, oldest first."""
        file = tmp_path / "history.json"
        store = HistoryStore(file)
        store.add(RunRecord(START_TIME, "https://example.com/été", RunStatus.BLOCKED, 0, 0, 0.5))
        store.add(self._record(1))
        text = file.read_bytes().decode("utf-8")
        assert "été" in text
        assert '\n  "runs": [\n' in text
        document = json.loads(text)
        assert document["version"] == 1
        assert document["runs"][0] == {
            "started_at": "2026-01-05T09:30:15.123456+00:00",
            "start_url": "https://example.com/été",
            "status": "blocked",
            "pages_scraped": 0,
            "row_count": 0,
            "duration_seconds": 0.5,
        }


class TestHistoryStoreTimes:
    """Checks that start times are read back exactly."""

    @pytest.mark.parametrize(
        "started_at",
        [
            START_TIME,
            datetime(2026, 7, 1, 23, 59, 59, tzinfo=timezone(timedelta(hours=5, minutes=30))),
            datetime(2026, 3, 29, 1, 0, 0, 1, tzinfo=timezone(timedelta(hours=-3))),
            datetime(2026, 1, 5, 9, 30),
        ],
        ids=["utc-microseconds", "positive-offset", "negative-offset", "naive"],
    )
    def test_start_time_round_trips_exactly(self, tmp_path: Path, started_at: datetime) -> None:
        """The same instant, offset and precision come back; a naive time stays naive."""
        store = HistoryStore(tmp_path / "history.json")
        store.add(RunRecord(started_at, PAGE_URL, RunStatus.COMPLETED, 1, 1, 1.0))
        (loaded,) = store.records()
        assert loaded.started_at == started_at
        assert loaded.started_at.utcoffset() == started_at.utcoffset()


class TestHistoryStoreLimit:
    """Checks that the history keeps only the newest runs."""

    def _record(self, number: int) -> RunRecord:
        """Return a run told apart by its number."""
        started = START_TIME + timedelta(seconds=number)
        return RunRecord(started, f"{PAGE_URL}?run={number}", RunStatus.COMPLETED, 1, 1, 1.0)

    def test_oldest_runs_are_dropped_past_the_limit(self, tmp_path: Path) -> None:
        """With room for three runs, adding five keeps the newest three."""
        store = HistoryStore(tmp_path / "history.json", max_records=3)
        for number in range(5):
            store.add(self._record(number))
        assert store.records() == (self._record(4), self._record(3), self._record(2))

    def test_declared_limit_applies_by_default(self, tmp_path: Path) -> None:
        """A full file of ``MAX_HISTORY_RECORDS`` runs loses its oldest run on the next add."""
        file = tmp_path / "history.json"
        store = HistoryStore(file)
        store.add(self._record(0))
        document = json.loads(file.read_text(encoding="utf-8"))
        template = document["runs"][0]
        document["runs"] = [
            {**template, "start_url": f"{PAGE_URL}?run={number}"}
            for number in range(MAX_HISTORY_RECORDS)
        ]
        file.write_text(json.dumps(document), encoding="utf-8")
        store.add(self._record(MAX_HISTORY_RECORDS))
        records = store.records()
        assert len(records) == MAX_HISTORY_RECORDS
        assert records[0] == self._record(MAX_HISTORY_RECORDS)
        assert records[-1].start_url == f"{PAGE_URL}?run=1"

    def test_longer_file_is_read_up_to_the_limit(self, tmp_path: Path) -> None:
        """A file written with a larger limit is read as its newest runs only."""
        file = tmp_path / "history.json"
        writer = HistoryStore(file, max_records=5)
        for number in range(5):
            writer.add(self._record(number))
        assert HistoryStore(file, max_records=2).records() == (self._record(4), self._record(3))

    @pytest.mark.parametrize("max_records", [0, -1])
    def test_limit_below_one_is_rejected(self, tmp_path: Path, max_records: int) -> None:
        """A history must be able to hold at least one run."""
        with pytest.raises(ValueError, match="max_records"):
            HistoryStore(tmp_path / "history.json", max_records=max_records)


class TestHistoryStoreDamagedFile:
    """Checks that a damaged history file is reported and never overwritten."""

    @pytest.mark.parametrize(
        "content",
        [
            "",
            "{not json",
            "[]",
            '{"version": 1}',
            '{"version": 1, "runs": {}}',
            '{"version": 2, "runs": []}',
            '{"version": true, "runs": []}',
            '{"version": 1.0, "runs": []}',
            '{"version": 1, "runs": [], "extra": 0}',
            '{"version": 1, "runs": [5]}',
            '{"version": 1, "runs": [{}]}',
            '{"version": 1, "runs": [' + VALID_RUN.replace('"completed"', '"done"') + "]}",
            '{"version": 1, "runs": [' + VALID_RUN.replace('"2026-01-05T', '"yesterday ') + "]}",
            '{"version": 1, "runs": [' + VALID_RUN.replace(": 2,", ": true,") + "]}",
            '{"version": 1, "runs": [' + VALID_RUN.replace("1,", "-1,") + "]}",
            '{"version": 1, "runs": [' + VALID_RUN.replace("3.5", "Infinity") + "]}",
            '{"version": 1, "runs": [' + VALID_RUN.replace("3.5", '"3.5"') + "]}",
            '{"version": 1, "runs": [' + VALID_RUN.replace('"https://e.com/"', "null") + "]}",
        ],
    )
    def test_damaged_file_is_refused(self, tmp_path: Path, content: str) -> None:
        """Invalid JSON, the wrong shape or a broken run raises ``StorageError``."""
        file = tmp_path / "history.json"
        file.write_text(content, encoding="utf-8")
        with pytest.raises(StorageError):
            HistoryStore(file).records()

    def test_valid_run_text_is_accepted(self, tmp_path: Path) -> None:
        """The run the damaged cases are made from is itself valid."""
        file = tmp_path / "history.json"
        file.write_text('{"version": 1, "runs": [' + VALID_RUN + "]}", encoding="utf-8")
        (record,) = HistoryStore(file).records()
        assert record.row_count == 2

    def test_add_to_a_damaged_file_leaves_it_untouched(self, tmp_path: Path) -> None:
        """A damaged history is reported instead of being replaced by a new one."""
        file = tmp_path / "history.json"
        file.write_text("{not json", encoding="utf-8")
        record = RunRecord(START_TIME, PAGE_URL, RunStatus.COMPLETED, 1, 1, 1.0)
        with pytest.raises(StorageError):
            HistoryStore(file).add(record)
        assert file.read_text(encoding="utf-8") == "{not json"

    def test_oversized_file_is_refused(self, tmp_path: Path) -> None:
        """A file larger than ``MAX_HISTORY_FILE_BYTES`` is not parsed."""
        file = tmp_path / "history.json"
        file.write_bytes(b" " * (MAX_HISTORY_FILE_BYTES + 1))
        with pytest.raises(StorageError, match="larger"):
            HistoryStore(file).records()

    def test_clear_removes_a_damaged_file(self, tmp_path: Path) -> None:
        """Clearing is the way out of a damaged history."""
        file = tmp_path / "history.json"
        file.write_text("{not json", encoding="utf-8")
        store = HistoryStore(file)
        store.clear()
        assert store.records() == ()
