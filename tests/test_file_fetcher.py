import os
import threading
import time
from pathlib import Path
from typing import Final

import pytest
import requests

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.downloads.file_fetcher import FileFetcher
from scrapelab.core.downloads.file_namer import FileNamer
from scrapelab.core.errors import (
    DataLimitError,
    DownloadFullError,
    ExportError,
    FetchError,
    NotAFileError,
    RobotsDisallowedError,
    RunCancelledError,
    UrlNotAllowedError,
)
from scrapelab.core.limits import MAX_FILE_BYTES, MAX_REDIRECTS
from scrapelab.core.models import RobotsVerdict
from scrapelab.core.policy.robots_gate import RobotsGate
from scrapelab.core.policy.robots_rule_finder import RobotsRuleFinder
from scrapelab.core.policy.url_policy import UrlPolicy
from tests.support.sample_site import SITE_FOLDER, SampleSite
from tests.support.trickle_mode import TrickleMode
from tests.support.trickle_server import TrickleServer

ROBOTS_PATH: Final[str] = "/robots.txt"
PHOTO_PATH: Final[str] = "/files/photo.png"
LEDGER_PATH: Final[str] = "/private/ledger.pdf"
PHOTO_BYTES: Final[bytes] = (SITE_FOLDER / "files" / "photo.png").read_bytes()
SHORT_TIMEOUT_SECONDS: Final[float] = 0.4
LONG_TRICKLE_SECONDS: Final[float] = 3.0
STOP_AFTER_SECONDS: Final[float] = 0.3
PROMPT_END_SECONDS: Final[float] = 1.5
HANGUP_WAIT_SECONDS: Final[float] = 2.0
SMALL_LIMIT_BYTES: Final[int] = 1_000
BIG_FILE_BYTES: Final[int] = 5_000
PACKED_FILE_BYTES: Final[int] = 50_000


class AllowingRobotsGate(RobotsGate):
    """A robots gate that allows every address without downloading robots.txt.

    It stands for a site whose robots.txt was already read and allows everything, so a
    test against the trickle server, which answers every request too slowly, measures
    the file request alone.
    """

    def check(self, url: str) -> RobotsVerdict:
        """Allow the address.

        Args:
            url: Absolute address about to be requested.

        Returns:
            A verdict that allows the address, with no rule.
        """
        return RobotsVerdict(url=url, allowed=True, robots_url="", rule="")


class TestFileFetcher:
    """Behaviour of FileFetcher against the local sample site and the trickle server."""

    def test_file_is_saved_byte_for_byte(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A PNG is saved under its own name, unchanged, after robots.txt was asked."""
        path = self._fetcher(sample_site, http_session).fetch(sample_site.url(PHOTO_PATH), tmp_path)
        assert path == tmp_path / "photo.png"
        assert path.read_bytes() == PHOTO_BYTES
        assert self._entries(tmp_path) == ["photo.png"]
        assert sample_site.hits == (ROBOTS_PATH, PHOTO_PATH)

    @pytest.mark.skipif(os.name != "nt", reason="the mark is a Windows file stream")
    def test_saved_file_is_marked_as_downloaded_on_windows(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A saved file carries the Internet zone mark, so Windows warns before opening it."""
        path = self._fetcher(sample_site, http_session).fetch(sample_site.url(PHOTO_PATH), tmp_path)
        mark = Path(f"{path}:Zone.Identifier").read_text(encoding="ascii")
        assert "ZoneId=3" in mark
        assert path.read_bytes() == PHOTO_BYTES

    def test_name_comes_from_the_content_type(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """An address without an extension gets the one its content type stands for."""
        fetcher = self._fetcher(sample_site, http_session)
        path = fetcher.fetch(sample_site.url("/files/named/picture"), tmp_path)
        assert path.name == "picture.png"

    def test_same_name_twice_gets_a_number(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Two addresses with the same last part are both kept, the second with ``-2``."""
        fetcher = self._fetcher(sample_site, http_session)
        first = fetcher.fetch(sample_site.url(PHOTO_PATH), tmp_path)
        second = fetcher.fetch(sample_site.url("/files/named/photo.png"), tmp_path)
        assert (first.name, second.name) == ("photo.png", "photo-2.png")
        assert second.read_bytes() == PHOTO_BYTES

    def test_redirect_inside_the_site_is_followed(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A same-site redirect is followed and the file is named after where it ended."""
        fetcher = self._fetcher(sample_site, http_session)
        path = fetcher.fetch(sample_site.url("/redirect/file"), tmp_path)
        assert path.name == "photo.png"
        assert sample_site.hits == (ROBOTS_PATH, "/redirect/file", PHOTO_PATH)

    def test_redirect_to_another_host_is_refused_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A redirect to the ``localhost`` form is refused before that address is requested."""
        fetcher = self._fetcher(sample_site, http_session)
        with pytest.raises(UrlNotAllowedError, match="localhost"):
            fetcher.fetch(sample_site.url("/redirect/file-outside"), tmp_path)
        assert sample_site.hits == (ROBOTS_PATH, "/redirect/file-outside")
        assert self._entries(tmp_path) == []

    def test_redirect_into_a_disallowed_folder_is_refused_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """robots.txt is asked about the redirect's target before it is requested."""
        fetcher = self._fetcher(sample_site, http_session)
        with pytest.raises(RobotsDisallowedError) as caught:
            fetcher.fetch(sample_site.url("/redirect/file-private"), tmp_path)
        assert caught.value.verdict.url == sample_site.url(LEDGER_PATH)
        assert "Disallow: /private/" in caught.value.verdict.rule
        assert sample_site.hits == (ROBOTS_PATH, "/redirect/file-private")
        assert self._entries(tmp_path) == []

    def test_disallowed_file_is_refused_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A file robots.txt forbids is never requested, even when asked for directly."""
        fetcher = self._fetcher(sample_site, http_session)
        with pytest.raises(RobotsDisallowedError):
            fetcher.fetch(sample_site.url(LEDGER_PATH), tmp_path)
        assert sample_site.hits == (ROBOTS_PATH,)

    def test_address_on_another_host_is_refused_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """The policy refuses another host before anything is sent, robots.txt included."""
        fetcher = self._fetcher(sample_site, http_session)
        with pytest.raises(UrlNotAllowedError):
            fetcher.fetch(sample_site.other_host_url(PHOTO_PATH), tmp_path)
        assert sample_site.hits == ()

    def test_page_is_refused_as_not_a_file(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """An HTML answer is a page to scrape, not a file to save, and nothing is written."""
        fetcher = self._fetcher(sample_site, http_session)
        with pytest.raises(NotAFileError, match="is a web page, not a file") as caught:
            fetcher.fetch(sample_site.url("/index.html"), tmp_path)
        assert isinstance(caught.value, FetchError)
        assert self._entries(tmp_path) == []

    def test_missing_file_is_worded(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A 404 is reported in plain words and leaves no file behind."""
        fetcher = self._fetcher(sample_site, http_session)
        with pytest.raises(FetchError, match="answered 404 Not Found: the page does not exist"):
            fetcher.fetch(sample_site.url("/files/missing.png"), tmp_path)
        assert self._entries(tmp_path) == []

    def test_declared_size_over_the_limit_is_refused(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A Content-Length over the limit is refused before the body is read."""
        sample_site.set_big_bytes(BIG_FILE_BYTES)
        fetcher = self._fetcher(sample_site, http_session, max_bytes=SMALL_LIMIT_BYTES)
        with pytest.raises(DataLimitError, match=f"declares {BIG_FILE_BYTES} bytes"):
            fetcher.fetch(sample_site.url("/files/big.bin"), tmp_path)
        assert self._entries(tmp_path) == []

    def test_unsized_body_over_the_limit_is_abandoned(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A body without Content-Length is counted while it is written, and then removed."""
        sample_site.set_big_bytes(BIG_FILE_BYTES)
        fetcher = self._fetcher(sample_site, http_session, max_bytes=SMALL_LIMIT_BYTES)
        with pytest.raises(DataLimitError, match=f"larger than the {SMALL_LIMIT_BYTES} bytes"):
            fetcher.fetch(sample_site.url("/files/big-unsized.bin"), tmp_path)
        assert self._entries(tmp_path) == []

    def test_compressed_body_is_counted_after_decoding(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A small gzip answer that unpacks past the limit is refused by its decoded size."""
        sample_site.set_big_bytes(PACKED_FILE_BYTES)
        fetcher = self._fetcher(sample_site, http_session, max_bytes=SMALL_LIMIT_BYTES * 10)
        with pytest.raises(DataLimitError, match="larger than"):
            fetcher.fetch(sample_site.url("/files/packed.bin"), tmp_path)
        assert self._entries(tmp_path) == []

    def test_file_of_exactly_the_limit_is_saved(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """The limit is the largest size allowed, not the first size refused."""
        fetcher = self._fetcher(sample_site, http_session, max_bytes=len(PHOTO_BYTES))
        assert fetcher.fetch(sample_site.url(PHOTO_PATH), tmp_path).read_bytes() == PHOTO_BYTES

    def test_room_left_in_the_download_lowers_the_limit(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """``room_bytes`` below ``max_bytes`` is the limit for this one file."""
        fetcher = self._fetcher(sample_site, http_session)
        with pytest.raises(DownloadFullError, match=f"only {len(PHOTO_BYTES) - 1} are left"):
            fetcher.fetch(sample_site.url(PHOTO_PATH), tmp_path, room_bytes=len(PHOTO_BYTES) - 1)
        assert self._entries(tmp_path) == []
        with pytest.raises(ValueError, match="room_bytes"):
            fetcher.fetch(sample_site.url(PHOTO_PATH), tmp_path, room_bytes=-1)

    @pytest.mark.parametrize("path", ["/files/big.bin", "/files/big-unsized.bin"])
    def test_file_over_the_file_limit_is_too_large_whatever_the_room(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path, path: str
    ) -> None:
        """A file over ``max_bytes`` is plain ``DataLimitError``, even with little room left.

        So the caller can skip it instead of ending the whole download.
        """
        sample_site.set_big_bytes(BIG_FILE_BYTES)
        fetcher = self._fetcher(sample_site, http_session, max_bytes=SMALL_LIMIT_BYTES)
        with pytest.raises(DataLimitError) as raised:
            fetcher.fetch(sample_site.url(path), tmp_path, room_bytes=SMALL_LIMIT_BYTES // 2)
        assert not isinstance(raised.value, DownloadFullError)
        assert f"{SMALL_LIMIT_BYTES} are allowed" in str(raised.value) or (
            f"larger than the {SMALL_LIMIT_BYTES} bytes" in str(raised.value)
        )
        assert self._entries(tmp_path) == []

    @pytest.mark.parametrize("path", ["/files/big.bin", "/files/big-unsized.bin"])
    def test_file_within_the_file_limit_but_not_the_room_is_download_full(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path, path: str
    ) -> None:
        """A file within ``max_bytes`` that passes ``room_bytes`` raises ``DownloadFullError``.

        Without a Content-Length the body is read on, unwritten, to tell the two apart.
        """
        sample_site.set_big_bytes(BIG_FILE_BYTES)
        fetcher = self._fetcher(sample_site, http_session, max_bytes=BIG_FILE_BYTES)
        with pytest.raises(DownloadFullError, match=f"only {SMALL_LIMIT_BYTES} are left"):
            fetcher.fetch(sample_site.url(path), tmp_path, room_bytes=SMALL_LIMIT_BYTES)
        assert self._entries(tmp_path) == []

    def test_endless_redirect_ends_after_the_declared_hops(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A redirect to itself is followed ``MAX_REDIRECTS`` times, then refused."""
        fetcher = self._fetcher(sample_site, http_session)
        with pytest.raises(FetchError, match=f"more than {MAX_REDIRECTS} times"):
            fetcher.fetch(sample_site.url("/redirect/loop"), tmp_path)
        assert sample_site.hits.count("/redirect/loop") == MAX_REDIRECTS + 1

    def test_trickling_file_ends_at_its_deadline(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A body that keeps coming is cut at the time limit, and its part is removed."""
        sample_site.set_trickle_seconds(LONG_TRICKLE_SECONDS)
        fetcher = self._fetcher(sample_site, http_session, timeout_seconds=SHORT_TIMEOUT_SECONDS)
        started = time.monotonic()
        with pytest.raises(FetchError, match=f"took longer than {SHORT_TIMEOUT_SECONDS} s"):
            fetcher.fetch(sample_site.url("/files/trickle.bin"), tmp_path)
        assert time.monotonic() - started < PROMPT_END_SECONDS
        assert self._entries(tmp_path) == []

    def test_trickling_headers_end_at_the_deadline(
        self, trickle_server: TrickleServer, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Headers that come one byte at a time are cut at the time limit, socket closed."""
        url = trickle_server.url("/file.bin")
        fetcher = self._trickle_fetcher(url, http_session, CancelFlag())
        started = time.monotonic()
        with pytest.raises(FetchError, match="took longer than"):
            fetcher.fetch(url, tmp_path)
        assert time.monotonic() - started < PROMPT_END_SECONDS
        assert trickle_server.wait_for_hangups(1, HANGUP_WAIT_SECONDS)

    def test_stop_ends_a_trickling_file_at_once(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Stop during the body ends the download within a moment and leaves nothing."""
        sample_site.set_trickle_seconds(LONG_TRICKLE_SECONDS)
        cancel = CancelFlag()
        fetcher = self._fetcher(sample_site, http_session, cancel=cancel)
        timer = threading.Timer(STOP_AFTER_SECONDS, cancel.cancel)
        started = time.monotonic()
        timer.start()
        with pytest.raises(RunCancelledError):
            fetcher.fetch(sample_site.url("/files/trickle.bin"), tmp_path)
        timer.join()
        assert time.monotonic() - started < PROMPT_END_SECONDS
        assert self._entries(tmp_path) == []

    def test_stop_ends_a_silent_server_at_once(
        self, trickle_server: TrickleServer, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """Stop while the server says nothing cuts the connection at once."""
        trickle_server.set_mode(TrickleMode.SILENT)
        url = trickle_server.url("/file.bin")
        cancel = CancelFlag()
        fetcher = self._trickle_fetcher(url, http_session, cancel, timeout_seconds=30.0)
        timer = threading.Timer(STOP_AFTER_SECONDS, cancel.cancel)
        started = time.monotonic()
        timer.start()
        with pytest.raises(RunCancelledError):
            fetcher.fetch(url, tmp_path)
        timer.join()
        assert time.monotonic() - started < PROMPT_END_SECONDS
        assert trickle_server.wait_for_hangups(1, HANGUP_WAIT_SECONDS)

    def test_stopped_download_requests_nothing(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A download already stopped sends no request at all."""
        cancel = CancelFlag()
        cancel.cancel()
        fetcher = self._fetcher(sample_site, http_session, cancel=cancel)
        with pytest.raises(RunCancelledError):
            fetcher.fetch(sample_site.url(PHOTO_PATH), tmp_path)
        assert sample_site.hits == ()

    def test_missing_folder_is_refused_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session, tmp_path: Path
    ) -> None:
        """A folder that does not exist is an export error, found before any request."""
        fetcher = self._fetcher(sample_site, http_session)
        with pytest.raises(ExportError, match="does not exist"):
            fetcher.fetch(sample_site.url(PHOTO_PATH), tmp_path / "gone")
        assert sample_site.hits == ()

    @pytest.mark.parametrize(
        ("timeout_seconds", "max_bytes"),
        [(0.0, 10), (float("nan"), 10), (1.0, 0), (1.0, MAX_FILE_BYTES + 1)],
    )
    def test_unusable_limits_are_refused(
        self,
        sample_site: SampleSite,
        http_session: requests.Session,
        timeout_seconds: float,
        max_bytes: int,
    ) -> None:
        """A time limit that is not positive and finite, or a size outside its range, is refused."""
        with pytest.raises(ValueError, match="must be"):
            self._fetcher(sample_site, http_session, None, timeout_seconds, max_bytes)

    def _fetcher(
        self,
        site: SampleSite,
        session: requests.Session,
        cancel: CancelFlag | None = None,
        timeout_seconds: float = 5.0,
        max_bytes: int = MAX_FILE_BYTES,
    ) -> FileFetcher:
        """Build a fetcher for the sample site with its real robots gate."""
        flag = CancelFlag() if cancel is None else cancel
        policy = UrlPolicy(site.url("/index.html"))
        robots = RobotsGate(session, policy, RobotsRuleFinder(), flag)
        return FileFetcher(session, policy, robots, FileNamer(), flag, timeout_seconds, max_bytes)

    def _trickle_fetcher(
        self,
        url: str,
        session: requests.Session,
        cancel: CancelFlag,
        timeout_seconds: float = SHORT_TIMEOUT_SECONDS,
    ) -> FileFetcher:
        """Build a fetcher for the trickle server whose robots gate allows everything."""
        policy = UrlPolicy(url)
        robots = AllowingRobotsGate(session, policy, RobotsRuleFinder(), cancel)
        return FileFetcher(session, policy, robots, FileNamer(), cancel, timeout_seconds)

    def _entries(self, folder: Path) -> list[str]:
        """The names in a folder, temporary files included, sorted."""
        return sorted(entry.name for entry in folder.iterdir())
