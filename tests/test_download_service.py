import logging
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Final

import pytest
import requests

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.downloads.download_service import DownloadService
from scrapelab.core.limits import (
    FILE_TIMEOUT_SECONDS,
    MAX_DELAY_SECONDS,
    MAX_DOWNLOAD_BYTES,
    MAX_DOWNLOAD_FILES,
    MAX_DOWNLOADS_FOLDER_BYTES,
    MAX_DOWNLOADS_FOLDER_ENTRIES,
    MAX_FILE_BYTES,
)
from scrapelab.core.models import Dataset, DatasetKind, DownloadResult, LogLevel
from tests.support.recording_observer import RecordingObserver
from tests.support.robots_mode import RobotsMode
from tests.support.sample_site import SITE_FOLDER, SampleSite

DOWNLOAD_LOGGER: Final[str] = "scrapelab.core.downloads.download_service"
EXPECTS_PROGRAM_ERROR: Final[str] = "expects_program_error"
ROBOTS_PATH: Final[str] = "/robots.txt"
HOME_PATH: Final[str] = "/index.html"
PHOTO_PATH: Final[str] = "/files/photo.png"
REPORT_PATH: Final[str] = "/files/report.pdf"
LEDGER_PATH: Final[str] = "/private/ledger.pdf"
TRICKLE_PATH: Final[str] = "/files/trickle.bin"
PHOTO_BYTES: Final[bytes] = (SITE_FOLDER / "files" / "photo.png").read_bytes()
REPORT_BYTES: Final[bytes] = (SITE_FOLDER / "files" / "report.pdf").read_bytes()
IMAGE_COLUMNS: Final[tuple[str, ...]] = ("page_url", "src", "alt")
TEST_TIMEOUT_SECONDS: Final[float] = 5.0
SHORT_TIMEOUT_SECONDS: Final[float] = 0.3
LONG_TRICKLE_SECONDS: Final[float] = 3.0
LONG_DELAY_SECONDS: Final[float] = 5.0
STOP_AFTER_SECONDS: Final[float] = 0.3
PROMPT_END_SECONDS: Final[float] = 1.5
SMALL_LIMIT_BYTES: Final[int] = 1_000
BIG_FILE_BYTES: Final[int] = 5_000
FAILING_PROGRESS_CALL: Final[int] = 2
MANY_REFUSED: Final[int] = 5_000
SMALL_FOLDER_ENTRIES: Final[int] = 3


class FailingObserver(RecordingObserver):
    """An observer that raises an unexpected error at its second progress report.

    It stands for a fault in the program in the middle of a download, after one file
    was saved.
    """

    def progress(self, page_number: int, max_pages: int) -> None:
        """Keep the report, then fail on the second one.

        Args:
            page_number: Position of the file in the download, starting at 1.
            max_pages: Files the download tries.

        Raises:
            RuntimeError: On the second report.
        """
        super().progress(page_number, max_pages)
        if len(self.progress_calls) == FAILING_PROGRESS_CALL:
            raise RuntimeError("the observer broke")


class TestDownloadService:
    """Behaviour of DownloadService against the local sample site."""

    @pytest.fixture(autouse=True)
    def download_errors_fail_the_test(
        self, request: pytest.FixtureRequest, caplog: pytest.LogCaptureFixture
    ) -> Iterator[None]:
        """Fail a test in which the service logged a programming error it did not expect.

        Args:
            request: The running test, to see which fixtures it asked for.
            caplog: The log records of the test.

        Yields:
            Nothing; the check runs after the test.
        """
        yield
        if EXPECTS_PROGRAM_ERROR in request.fixturenames:
            return
        records = caplog.get_records("call")
        crashes = [record for record in records if record.name == DOWNLOAD_LOGGER]
        assert not crashes, crashes[0].getMessage()

    def test_address_columns_of_images_links_and_records(
        self, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Columns with at least one absolute http or https cell are found; page_url is not."""
        service = DownloadService(http_session, tmp_path)
        images = Dataset("Images", DatasetKind.IMAGES, IMAGE_COLUMNS, (
            ("http://a.test/", "http://a.test/x.png", "An image"),
        ))
        links = Dataset("Links", DatasetKind.LINKS, ("page_url", "text", "url"), (
            ("http://a.test/", "Home", "http://a.test/"),
        ))
        records = Dataset(
            "Records",
            DatasetKind.RECORDS,
            ("page_url", "title", "picture", "link", "ftp"),
            (
                ("http://a.test/", "http is fun", "/img/a.png", "", "ftp://a.test/f"),
                ("http://a.test/", "https://", "img/b.png", "  HTTPS://a.test/b ", "http:/x"),
            ),
        )
        assert service.address_columns(images) == ("src",)
        assert service.address_columns(links) == ("url",)
        assert service.address_columns(records) == ("link",)
        empty = Dataset("Empty", DatasetKind.IMAGES, IMAGE_COLUMNS, ())
        assert service.address_columns(empty) == ()

    @pytest.mark.parametrize("column", ["missing", "page_url"])
    def test_unknown_or_page_column_is_refused(
        self, http_session: requests.Session, tmp_path: Path, column: str
    ) -> None:
        """Only a column of the dataset other than page_url can be downloaded."""
        service = DownloadService(http_session, tmp_path)
        dataset = Dataset("Images", DatasetKind.IMAGES, IMAGE_COLUMNS, ())
        with pytest.raises(ValueError, match=column):
            service.run(dataset, column, RecordingObserver(), CancelFlag())

    def test_files_are_saved_in_a_new_folder(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Each file is saved unchanged, its path goes into the file column, and it is logged."""
        observer = RecordingObserver()
        cells = (sample_site.url(PHOTO_PATH), sample_site.url(REPORT_PATH))
        result = self._run(sample_site, http_session, tmp_path, cells, observer)
        root = (tmp_path / "downloads").resolve()
        assert result.folder.parent == root
        assert result.folder.name.startswith("Images_")
        assert (result.saved, result.skipped, result.failed) == (2, 0, 0)
        assert not result.cancelled
        assert result.message == f"Saved 2 files to {result.folder}."
        assert result.dataset.columns == (*IMAGE_COLUMNS, "file")
        paths = [Path(row[-1]) for row in result.dataset.rows]
        assert paths == [result.folder / "photo.png", result.folder / "report.pdf"]
        assert paths[0].read_bytes() == PHOTO_BYTES
        assert paths[1].read_bytes() == REPORT_BYTES
        assert observer.progress_calls == ((1, 2), (2, 2))
        assert f"Saved {cells[0]} as photo.png ({len(PHOTO_BYTES)} bytes)." in observer.messages
        assert observer.messages[-1] == result.message
        assert sample_site.hits == (ROBOTS_PATH, PHOTO_PATH, REPORT_PATH)

    def test_each_address_is_downloaded_once(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Rows that hold the same address, written differently, share one file."""
        cells = (
            sample_site.url(PHOTO_PATH),
            "files/photo.png",
            f" {sample_site.url(PHOTO_PATH)}#top ",
            "/listing/../files/photo.png",
        )
        observer = RecordingObserver()
        result = self._run(sample_site, http_session, tmp_path, cells, observer)
        assert result.saved == 1
        assert sample_site.hits.count(PHOTO_PATH) == 1
        assert {row[-1] for row in result.dataset.rows} == {str(result.folder / "photo.png")}
        assert "Found 1 address to save." in observer.messages

    def test_relative_address_is_read_against_its_own_row(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A relative cell is joined to the page address of its own row."""
        dataset = Dataset("Images", DatasetKind.IMAGES, IMAGE_COLUMNS, (
            (sample_site.url(HOME_PATH), "files/photo.png", ""),
            (sample_site.url("/listing/page-1.html"), "../files/report.pdf", ""),
        ))
        result = self._service(http_session, tmp_path).run(
            dataset, "src", RecordingObserver(), CancelFlag()
        )
        assert result.saved == 2
        assert sample_site.hits == (ROBOTS_PATH, PHOTO_PATH, REPORT_PATH)

    def test_same_file_name_from_two_addresses_is_numbered(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Two different addresses ending in ``photo.png`` give it and ``photo-2.png``."""
        cells = (sample_site.url(PHOTO_PATH), sample_site.url("/files/named/photo.png"))
        result = self._run(sample_site, http_session, tmp_path, cells)
        names = [Path(row[-1]).name for row in result.dataset.rows]
        assert names == ["photo.png", "photo-2.png"]

    def test_every_outcome_is_counted_and_refused_files_are_never_requested(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Saved, skipped and failed addresses are counted, and the loop goes on after each."""
        sample_site.set_big_bytes(BIG_FILE_BYTES)
        cells = (
            sample_site.url(PHOTO_PATH),
            sample_site.other_host_url("/files/named/elsewhere.png"),
            sample_site.url(LEDGER_PATH),
            sample_site.url(HOME_PATH),
            sample_site.url("/files/missing.png"),
            sample_site.url("/files/big.bin"),
            sample_site.url("/redirect/file-outside"),
            sample_site.url("/redirect/file-private"),
            "mailto:shop@example.com",
            "   ",
        )
        observer = RecordingObserver()
        service = self._service(http_session, tmp_path, max_file_bytes=SMALL_LIMIT_BYTES)
        result = service.run(self._dataset(sample_site, cells), "src", observer, CancelFlag())
        assert (result.saved, result.skipped, result.failed) == (1, 7, 1)
        assert result.message == f"Saved 1 file to {result.folder}; 7 skipped, 1 failed."
        assert [bool(row[-1]) for row in result.dataset.rows] == [True] + [False] * 9
        assert LEDGER_PATH not in sample_site.hits
        assert "/files/named/elsewhere.png" not in sample_site.hits
        assert sample_site.hits.count(PHOTO_PATH) == 1
        assert observer.progress_calls[-1] == (7, 7)
        warnings = "\n".join(observer.messages_at(LogLevel.WARNING))
        refused = f"Skipped 2 addresses that are not on this site, such as {cells[1]} ("
        assert refused in warnings
        assert f"Skipped {cells[2]}: robots.txt does not allow it (" in warnings
        assert "Disallow: /private/" in warnings
        assert f"Skipped {cells[3]}: it is a web page, not a file." in warnings
        assert f"Could not save {cells[4]}: " in warnings
        assert "404 Not Found" in warnings
        assert f"Skipped {cells[5]}: it is too large (" in warnings
        assert f"Skipped {cells[6]}: it redirects off this site (" in warnings
        assert f"Skipped {cells[7]}: it redirects to {sample_site.url(LEDGER_PATH)}" in warnings
        assert "mailto:" not in warnings

    def test_addresses_beyond_the_file_limit_are_skipped(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Only the first ``max_files`` addresses are tried; one line says how many are not."""
        cells = (
            sample_site.url(PHOTO_PATH),
            sample_site.url(REPORT_PATH),
            sample_site.url("/files/named/third.png"),
        )
        observer = RecordingObserver()
        service = self._service(http_session, tmp_path, max_files=2)
        result = service.run(self._dataset(sample_site, cells), "src", observer, CancelFlag())
        assert (result.saved, result.skipped) == (2, 1)
        assert "/files/named/third.png" not in sample_site.hits
        message = "Only the first 2 different addresses on this site are tried; 1 more is skipped."
        assert message in observer.messages
        assert result.message == f"Saved 2 files to {result.folder}; 1 skipped."

    def test_refused_addresses_do_not_use_up_the_file_limit(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Addresses on other sites are skipped first; the file limit counts the others only."""
        others = tuple(
            sample_site.other_host_url(f"/files/named/other-{index}.png") for index in range(5)
        )
        cells = (*others, sample_site.url(PHOTO_PATH), sample_site.url(REPORT_PATH))
        observer = RecordingObserver()
        service = self._service(http_session, tmp_path, max_files=2)
        result = service.run(self._dataset(sample_site, cells), "src", observer, CancelFlag())
        assert (result.saved, result.skipped, result.failed) == (2, 5, 0)
        assert result.message == f"Saved 2 files to {result.folder}; 5 skipped."
        assert sample_site.hits == (ROBOTS_PATH, PHOTO_PATH, REPORT_PATH)
        assert observer.progress_calls == ((1, 2), (2, 2))

    def test_many_refused_addresses_are_reported_in_one_line(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Thousands of addresses on other sites give one warning, naming the first."""
        cells = tuple(f"https://elsewhere.test/{index}.png" for index in range(MANY_REFUSED))
        observer = RecordingObserver()
        result = self._run(sample_site, http_session, tmp_path, cells, observer)
        assert (result.saved, result.skipped, result.failed) == (0, MANY_REFUSED, 0)
        warnings = observer.messages_at(LogLevel.WARNING)
        refused = [line for line in warnings if "not on this site" in line]
        assert len(refused) == 1
        assert refused[0].startswith(
            f"Skipped {MANY_REFUSED} addresses that are not on this site, such as {cells[0]} ("
        )
        assert result.message == f"No file was saved; {MANY_REFUSED} skipped."
        assert sample_site.hits == ()
        assert not (tmp_path / "downloads").exists()

    def test_one_refused_address_is_named(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A single address on another site is named in the line, without "such as"."""
        cells = (sample_site.other_host_url("/files/named/x.png"), sample_site.url(PHOTO_PATH))
        observer = RecordingObserver()
        result = self._run(sample_site, http_session, tmp_path, cells, observer)
        assert (result.saved, result.skipped) == (1, 1)
        expected = f"Skipped 1 address that is not on this site: {cells[0]} ("
        assert any(line.startswith(expected) for line in observer.messages)

    @pytest.mark.parametrize("big_path", ["/files/big.bin", "/files/big-unsized.bin"])
    def test_too_large_file_with_little_room_left_is_skipped_not_final(
        self,
        sample_site: SampleSite,
        http_session: requests.Session,
        tmp_path: Path,
        big_path: str,
    ) -> None:
        """A file over the file limit is skipped as too large even when little room is left.

        The download goes on, and a later file that fits the room is still saved.
        """
        sample_site.set_big_bytes(BIG_FILE_BYTES)
        cells = (
            sample_site.url(PHOTO_PATH), sample_site.url(big_path), sample_site.url(REPORT_PATH)
        )
        observer = RecordingObserver()
        total = len(PHOTO_BYTES) + len(REPORT_BYTES) + 1
        service = self._service(
            http_session, tmp_path, max_file_bytes=SMALL_LIMIT_BYTES, max_total_bytes=total
        )
        result = service.run(self._dataset(sample_site, cells), "src", observer, CancelFlag())
        assert (result.saved, result.skipped, result.failed) == (2, 1, 0)
        assert f"Skipped {cells[1]}: it is too large (" in "\n".join(observer.messages)
        assert result.message == f"Saved 2 files to {result.folder}; 1 skipped."

    def test_total_size_limit_ends_the_download(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A file that would take the download past its byte limit ends it, kept files stay."""
        cells = (
            sample_site.url(PHOTO_PATH),
            sample_site.url(REPORT_PATH),
            sample_site.url("/files/named/third.png"),
        )
        service = self._service(http_session, tmp_path, max_total_bytes=len(PHOTO_BYTES) + 10)
        result = service.run(
            self._dataset(sample_site, cells), "src", RecordingObserver(), CancelFlag()
        )
        assert (result.saved, result.skipped, result.failed) == (1, 2, 0)
        assert result.message.startswith(f"Stopped at {cells[1]}: it would take the download")
        assert result.message.endswith(f"saved 1 file to {result.folder}; 2 skipped.")
        assert "/files/named/third.png" not in sample_site.hits
        assert self._entries(result.folder) == ["photo.png"]

    def test_stop_during_a_slow_file_keeps_what_was_saved(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Stop in the middle of a trickling file ends at once; no part of it is left."""
        sample_site.set_trickle_seconds(LONG_TRICKLE_SECONDS)
        cells = (
            sample_site.url(PHOTO_PATH),
            sample_site.url(TRICKLE_PATH),
            sample_site.url("/files/named/after.png"),
        )
        cancel = CancelFlag()
        timer = threading.Timer(STOP_AFTER_SECONDS, cancel.cancel)
        started = time.monotonic()
        timer.start()
        result = self._run(sample_site, http_session, tmp_path, cells, cancel=cancel)
        timer.join()
        assert time.monotonic() - started < PROMPT_END_SECONDS
        assert result.cancelled
        assert (result.saved, result.skipped, result.failed) == (1, 0, 0)
        assert result.message == f"Stopped on request; saved 1 file to {result.folder}."
        assert self._entries(result.folder) == ["photo.png"]
        assert "/files/named/after.png" not in sample_site.hits

    def test_stop_before_anything_was_saved_leaves_no_folder(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A download stopped during its first file removes its empty folder."""
        sample_site.set_trickle_seconds(LONG_TRICKLE_SECONDS)
        cancel = CancelFlag()
        timer = threading.Timer(STOP_AFTER_SECONDS, cancel.cancel)
        timer.start()
        result = self._run(sample_site, http_session, tmp_path, (sample_site.url(TRICKLE_PATH),),
                           cancel=cancel)
        timer.join()
        root = tmp_path / "downloads"
        assert result.cancelled
        assert result.message == "Stopped on request; no file was saved."
        assert result.folder == root
        assert self._entries(root) == []

    def test_stop_during_the_pause_between_files(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Stop while waiting between two files ends at once; the next file is not requested."""
        cells = (sample_site.url(PHOTO_PATH), sample_site.url(REPORT_PATH))
        cancel = CancelFlag()
        service = self._service(http_session, tmp_path, delay_seconds=LONG_DELAY_SECONDS)
        timer = threading.Timer(STOP_AFTER_SECONDS, cancel.cancel)
        started = time.monotonic()
        timer.start()
        result = service.run(self._dataset(sample_site, cells), "src", RecordingObserver(), cancel)
        timer.join()
        assert time.monotonic() - started < PROMPT_END_SECONDS
        assert (result.saved, result.cancelled) == (1, True)
        assert REPORT_PATH not in sample_site.hits

    def test_files_are_spaced_by_the_delay(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Two requested files are at least ``delay_seconds`` apart; refused ones cost no wait."""
        cells = (
            sample_site.url(LEDGER_PATH),
            sample_site.url(PHOTO_PATH),
            sample_site.url(REPORT_PATH),
        )
        service = self._service(http_session, tmp_path, delay_seconds=SHORT_TIMEOUT_SECONDS)
        started = time.monotonic()
        result = service.run(
            self._dataset(sample_site, cells), "src", RecordingObserver(), CancelFlag()
        )
        elapsed = time.monotonic() - started
        assert result.saved == 2
        assert SHORT_TIMEOUT_SECONDS <= elapsed < 2 * SHORT_TIMEOUT_SECONDS + PROMPT_END_SECONDS

    def test_stopped_download_requests_nothing(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A download whose flag is already raised sends no request and keeps no folder."""
        cancel = CancelFlag()
        cancel.cancel()
        result = self._run(sample_site, http_session, tmp_path, (sample_site.url(PHOTO_PATH),),
                           cancel=cancel)
        assert result.cancelled
        assert sample_site.hits == ()
        assert self._entries(tmp_path / "downloads") == []

    def test_unreadable_robots_txt_ends_the_download_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """When robots.txt cannot be read, no file is requested and the message says why."""
        sample_site.set_robots_mode(RobotsMode.SERVER_ERROR)
        cells = (sample_site.url(PHOTO_PATH), sample_site.url(REPORT_PATH))
        observer = RecordingObserver()
        result = self._run(sample_site, http_session, tmp_path, cells, observer)
        assert sample_site.hits == (ROBOTS_PATH,)
        assert result.saved == 0
        assert result.message.startswith(
            "The site's robots.txt could not be read, so no file was requested: "
        )
        assert observer.messages_at(LogLevel.ERROR) == (result.message,)
        assert self._entries(tmp_path / "downloads") == []

    def test_trickling_file_fails_at_its_deadline(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A file that takes longer than the time limit fails, and the next one is saved."""
        sample_site.set_trickle_seconds(LONG_TRICKLE_SECONDS)
        cells = (sample_site.url(TRICKLE_PATH), sample_site.url(PHOTO_PATH))
        observer = RecordingObserver()
        service = self._service(http_session, tmp_path, timeout_seconds=SHORT_TIMEOUT_SECONDS)
        result = service.run(self._dataset(sample_site, cells), "src", observer, CancelFlag())
        assert (result.saved, result.failed) == (1, 1)
        assert any(f"took longer than {SHORT_TIMEOUT_SECONDS} s" in m for m in observer.messages)
        assert self._entries(result.folder) == ["photo.png"]

    @pytest.mark.parametrize(
        "name",
        ["..\\..\\x", "../../escape", "CON", "a/b\\c", "NUL.txt", ":*?<>|", "...", "x" * 300],
    )
    def test_folder_never_leaves_the_root(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path, name: str
    ) -> None:
        """Whatever the dataset is called, its folder is a new, file-safe folder right in root."""
        dataset = Dataset(name, DatasetKind.IMAGES, IMAGE_COLUMNS, (
            (sample_site.url(HOME_PATH), sample_site.url(PHOTO_PATH), ""),
        ))
        result = self._service(http_session, tmp_path).run(
            dataset, "src", RecordingObserver(), CancelFlag()
        )
        assert result.saved == 1
        assert result.folder.parent == (tmp_path / "downloads").resolve()
        assert set(result.folder.name) <= set(
            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
        )
        assert self._entries(tmp_path) == ["downloads"]

    def test_two_downloads_get_two_folders(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A second download in the same second gets a numbered folder of its own."""
        cells = (sample_site.url(PHOTO_PATH),)
        first = self._run(sample_site, http_session, tmp_path, cells)
        second = self._run(sample_site, http_session, tmp_path, cells)
        assert first.folder != second.folder
        assert first.folder.parent == second.folder.parent
        assert (first.folder / "photo.png").is_file()
        assert (second.folder / "photo.png").is_file()

    def test_empty_folder_is_removed_when_nothing_was_saved(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """When every file fails, no folder is left and the result points at root."""
        cells = (sample_site.url("/files/missing.png"),)
        result = self._run(sample_site, http_session, tmp_path, cells)
        assert result.message == "No file was saved; 1 failed."
        assert result.folder == tmp_path / "downloads"
        assert self._entries(tmp_path / "downloads") == []
        assert result.dataset.rows[0][-1] == ""

    @pytest.mark.parametrize(
        ("columns", "expected"),
        [
            (("page_url", "src", "file"), "file_2"),
            (("page_url", "src", "file", "file_2"), "file_3"),
            (("page_url", "src", "file_3", "file"), "file_2"),
        ],
    )
    def test_file_column_gets_a_free_name(
        self,
        sample_site: SampleSite,
        http_session: requests.Session,
        tmp_path: Path,
        columns: tuple[str, ...],
        expected: str,
    ) -> None:
        """The new column is ``file``, or the first free ``file_<n>`` when that is taken."""
        row = (sample_site.url(HOME_PATH), sample_site.url(PHOTO_PATH)) + ("old",) * (
            len(columns) - 2
        )
        dataset = Dataset("Records", DatasetKind.RECORDS, columns, (row,))
        result = self._service(http_session, tmp_path).run(
            dataset, "src", RecordingObserver(), CancelFlag()
        )
        assert result.dataset.columns == (*columns, expected)
        assert result.dataset.rows[0][:-1] == row
        assert result.dataset.rows[0][-1] == str(result.folder / "photo.png")

    def test_column_without_addresses_requests_nothing(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Blank cells are ignored; with nothing to save, nothing is requested or created."""
        result = self._run(sample_site, http_session, tmp_path, ("", "  "))
        assert result.message == "The column src holds no address to save."
        assert sample_site.hits == ()
        assert not (tmp_path / "downloads").exists()

    def test_dataset_without_rows_has_nothing_to_save(
        self, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """An empty dataset ends at once with a message."""
        dataset = Dataset("Images", DatasetKind.IMAGES, IMAGE_COLUMNS, ())
        result = self._service(http_session, tmp_path).run(
            dataset, "src", RecordingObserver(), CancelFlag()
        )
        assert result.saved == 0
        assert "no rows" in result.message
        assert result.dataset.columns == (*IMAGE_COLUMNS, "file")

    def test_unusable_page_address_ends_before_anything_is_requested(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """When the first row's page address cannot be a site, the download cannot start."""
        dataset = Dataset("Images", DatasetKind.IMAGES, IMAGE_COLUMNS, (
            ("file:///C:/x.html", sample_site.url(PHOTO_PATH), ""),
        ))
        result = self._service(http_session, tmp_path).run(
            dataset, "src", RecordingObserver(), CancelFlag()
        )
        assert result.message.startswith("The download could not start: ")
        assert sample_site.hits == ()

    def test_unexpected_error_keeps_what_was_saved(
        self,
        sample_site: SampleSite,
        http_session: requests.Session,
        tmp_path: Path,
        caplog: pytest.LogCaptureFixture,
        expects_program_error: None,
    ) -> None:
        """A fault in the program ends the download with its files and is logged with a trace."""
        cells = (sample_site.url(PHOTO_PATH), sample_site.url(REPORT_PATH))
        observer = FailingObserver()
        with caplog.at_level(logging.ERROR, logger=DOWNLOAD_LOGGER):
            result = self._run(sample_site, http_session, tmp_path, cells, observer)
        assert result.saved == 1
        assert result.message == (
            "The download stopped because of an unexpected error in the program "
            f"(RuntimeError); saved 1 file to {result.folder}."
        )
        assert result.dataset.rows[0][-1] == str(result.folder / "photo.png")
        assert result.dataset.rows[1][-1] == ""
        assert REPORT_PATH not in sample_site.hits
        crashes = [record for record in caplog.records if record.name == DOWNLOAD_LOGGER]
        assert crashes
        assert crashes[0].exc_info is not None

    @pytest.mark.parametrize(
        ("counts", "seconds"),
        [
            ((0, 1, 1), (0.0, 1.0)),
            ((MAX_DOWNLOAD_FILES + 1, 1, 1), (0.0, 1.0)),
            ((1, 0, 1), (0.0, 1.0)),
            ((1, MAX_FILE_BYTES + 1, 1), (0.0, 1.0)),
            ((1, 1, 0), (0.0, 1.0)),
            ((1, 1, MAX_DOWNLOAD_BYTES + 1), (0.0, 1.0)),
            ((1, 1, 1), (-1.0, 1.0)),
            ((1, 1, 1), (MAX_DELAY_SECONDS + 1, 1.0)),
            ((1, 1, 1), (0.0, 0.0)),
            ((1, 1, 1), (0.0, float("inf"))),
            ((1, 1, 1), (0.0, FILE_TIMEOUT_SECONDS + 1)),
        ],
    )
    def test_unusable_limits_are_refused(
        self,
        http_session: requests.Session,
        tmp_path: Path,
        counts: tuple[int, int, int],
        seconds: tuple[float, float],
    ) -> None:
        """Every limit must lie within the declared one."""
        with pytest.raises(ValueError, match="must be"):
            DownloadService(http_session, tmp_path, *counts, *seconds)

    def test_limited_service_keeps_everything_but_the_two_limits(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """``limited`` gives a service on the same root that tries fewer files."""
        service = self._service(http_session, tmp_path)
        smaller = service.limited(1, len(PHOTO_BYTES) + len(REPORT_BYTES))
        assert smaller is not service
        assert smaller.root == service.root
        cells = (sample_site.url(PHOTO_PATH), sample_site.url(REPORT_PATH))
        observer = RecordingObserver()
        result = smaller.run(self._dataset(sample_site, cells), "src", observer, CancelFlag())
        assert (result.saved, result.skipped) == (1, 1)
        assert result.folder.parent == (tmp_path / "downloads").resolve()

    def test_limited_service_holds_the_total_it_was_given(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """The byte limit of a limited service ends its download like the service's own."""
        smaller = self._service(http_session, tmp_path).limited(2, len(PHOTO_BYTES))
        cells = (sample_site.url(PHOTO_PATH), sample_site.url(REPORT_PATH))
        result = smaller.run(
            self._dataset(sample_site, cells), "src", RecordingObserver(), CancelFlag()
        )
        assert (result.saved, result.skipped) == (1, 1)
        assert result.message.startswith(f"Stopped at {cells[1]}: it would take the download")

    @pytest.mark.parametrize(
        ("max_files", "max_total_bytes"),
        [(0, 1), (3, 1), (1, 0), (1, SMALL_LIMIT_BYTES + 1)],
    )
    def test_limited_service_cannot_go_beyond_its_parent(
        self, http_session: requests.Session, tmp_path: Path, max_files: int, max_total_bytes: int
    ) -> None:
        """Each limit of ``limited`` must lie within the service's own."""
        service = self._service(
            http_session, tmp_path, max_files=2, max_total_bytes=SMALL_LIMIT_BYTES
        )
        with pytest.raises(ValueError, match="must be between 1 and"):
            service.limited(max_files, max_total_bytes)

    def test_full_downloads_folder_ends_the_download_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A root holding ``max_folder_bytes`` refuses the download; not even robots.txt is read."""
        root = tmp_path / "downloads"
        (root / "Old_2026-01-01_00-00-00").mkdir(parents=True)
        (root / "Old_2026-01-01_00-00-00" / "old.bin").write_bytes(b"x" * SMALL_LIMIT_BYTES)
        service = DownloadService(
            http_session,
            root,
            timeout_seconds=TEST_TIMEOUT_SECONDS,
            max_folder_bytes=SMALL_LIMIT_BYTES,
        )
        observer = RecordingObserver()
        cells = (sample_site.url(PHOTO_PATH),)
        result = service.run(self._dataset(sample_site, cells), "src", observer, CancelFlag())
        assert sample_site.hits == ()
        assert result.saved == 0
        assert result.folder == root
        assert result.message == (
            f"The downloads folder {root} is full: it holds 1.0 KB, and a download may start "
            "only while it holds less than 1.0 KB. Delete the folders you no longer need "
            "from it, then try again."
        )
        assert observer.entries[-1].level is LogLevel.ERROR
        assert sorted(entry.name for entry in root.iterdir()) == ["Old_2026-01-01_00-00-00"]

    def test_downloads_folder_just_under_its_limit_is_used(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """One byte below ``max_folder_bytes`` the download goes ahead."""
        root = tmp_path / "downloads"
        root.mkdir()
        (root / "old.bin").write_bytes(b"x" * (SMALL_LIMIT_BYTES - 1))
        service = DownloadService(
            http_session,
            root,
            timeout_seconds=TEST_TIMEOUT_SECONDS,
            max_folder_bytes=SMALL_LIMIT_BYTES,
        )
        cells = (sample_site.url(PHOTO_PATH),)
        result = service.run(
            self._dataset(sample_site, cells), "src", RecordingObserver(), CancelFlag()
        )
        assert result.saved == 1

    def test_downloads_folder_with_too_many_entries_is_full(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """More files and folders than the walk may look at count as a full folder."""
        root = tmp_path / "downloads"
        root.mkdir()
        for index in range(SMALL_FOLDER_ENTRIES + 1):
            (root / f"{index}.bin").write_bytes(b"")
        service = DownloadService(
            http_session,
            root,
            timeout_seconds=TEST_TIMEOUT_SECONDS,
            max_folder_entries=SMALL_FOLDER_ENTRIES,
        )
        cells = (sample_site.url(PHOTO_PATH),)
        result = service.run(
            self._dataset(sample_site, cells), "src", RecordingObserver(), CancelFlag()
        )
        assert sample_site.hits == ()
        assert result.message == (
            f"The downloads folder {root} is full: it holds more than {SMALL_FOLDER_ENTRIES} "
            "files and folders, the most it may hold. Delete the folders you no longer need "
            "from it, then try again."
        )

    @pytest.mark.parametrize(
        ("max_folder_bytes", "max_folder_entries"),
        [
            (0, 1),
            (MAX_DOWNLOADS_FOLDER_BYTES + 1, 1),
            (1, 0),
            (1, MAX_DOWNLOADS_FOLDER_ENTRIES + 1),
        ],
    )
    def test_unusable_folder_limits_are_refused(
        self,
        http_session: requests.Session,
        tmp_path: Path,
        max_folder_bytes: int,
        max_folder_entries: int,
    ) -> None:
        """The folder limits may be lowered for tests, never raised."""
        with pytest.raises(ValueError, match="must be between"):
            DownloadService(
                http_session,
                tmp_path,
                max_folder_bytes=max_folder_bytes,
                max_folder_entries=max_folder_entries,
            )

    def _service(
        self,
        session: requests.Session,
        tmp_path: Path,
        max_files: int = MAX_DOWNLOAD_FILES,
        max_file_bytes: int = MAX_FILE_BYTES,
        max_total_bytes: int = 10 * MAX_FILE_BYTES,
        delay_seconds: float = 0.0,
        timeout_seconds: float = TEST_TIMEOUT_SECONDS,
    ) -> DownloadService:
        """Build a service under ``tmp_path / downloads`` with no pause between files."""
        return DownloadService(
            session,
            tmp_path / "downloads",
            max_files=max_files,
            max_file_bytes=max_file_bytes,
            max_total_bytes=max_total_bytes,
            delay_seconds=delay_seconds,
            timeout_seconds=timeout_seconds,
        )

    def _dataset(self, site: SampleSite, cells: tuple[str, ...]) -> Dataset:
        """An Images dataset found on the home page, one row per cell of ``src``."""
        page = site.url(HOME_PATH)
        rows = tuple((page, cell, f"image {number}") for number, cell in enumerate(cells))
        return Dataset("Images", DatasetKind.IMAGES, IMAGE_COLUMNS, rows)

    def _run(
        self,
        site: SampleSite,
        session: requests.Session,
        tmp_path: Path,
        cells: tuple[str, ...],
        observer: RecordingObserver | None = None,
        cancel: CancelFlag | None = None,
    ) -> DownloadResult:
        """Save the files of ``cells`` with the default test service."""
        return self._service(session, tmp_path).run(
            self._dataset(site, cells),
            "src",
            RecordingObserver() if observer is None else observer,
            CancelFlag() if cancel is None else cancel,
        )

    def _entries(self, folder: Path) -> list[str]:
        """The names in a folder, temporary files included, sorted."""
        return sorted(entry.name for entry in folder.iterdir())
