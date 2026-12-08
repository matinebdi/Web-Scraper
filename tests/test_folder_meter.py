import os
import sys
import time
from pathlib import Path
from typing import Final

import pytest

from scrapelab.core.downloads.folder_meter import FolderMeter
from scrapelab.core.errors import DataLimitError
from scrapelab.core.limits import MAX_DOWNLOADS_FOLDER_ENTRIES

SMALL_ENTRIES: Final[int] = 5
FILE_BYTES: Final[int] = 300
OUTSIDE_BYTES: Final[int] = 50_000
DEEP_FOLDERS: Final[int] = 60
MANY_FILES: Final[int] = 3_000
# Measured: about 0.05 s for 3 000 files; three times that and more for a busy machine.
MANY_FILES_SECONDS: Final[float] = 3.0


class TestFolderMeter:
    """Behaviour of FolderMeter on real folders under ``tmp_path``."""

    def test_missing_folder_holds_nothing(self, tmp_path: Path) -> None:
        """A folder that does not exist yet measures 0 bytes."""
        assert FolderMeter().measure(tmp_path / "missing") == 0

    def test_files_in_every_subfolder_are_added_up(self, tmp_path: Path) -> None:
        """The sizes of files at every depth are added; folders add nothing themselves."""
        (tmp_path / "a" / "b").mkdir(parents=True)
        (tmp_path / "top.bin").write_bytes(b"x" * FILE_BYTES)
        (tmp_path / "a" / "middle.bin").write_bytes(b"x" * FILE_BYTES)
        (tmp_path / "a" / "b" / "deep.bin").write_bytes(b"x" * FILE_BYTES)
        assert FolderMeter().measure(tmp_path) == 3 * FILE_BYTES

    def test_deep_nesting_is_walked_without_recursion(self, tmp_path: Path) -> None:
        """A chain of nested folders is measured to its bottom."""
        folder = tmp_path
        for index in range(DEEP_FOLDERS):
            folder = folder / f"d{index}"
        folder.mkdir(parents=True)
        (folder / "bottom.bin").write_bytes(b"x" * FILE_BYTES)
        assert FolderMeter().measure(tmp_path) == FILE_BYTES

    def test_more_entries_than_allowed_are_refused(self, tmp_path: Path) -> None:
        """Files and folders are both counted; one more than ``max_entries`` is refused."""
        (tmp_path / "sub").mkdir()
        for index in range(SMALL_ENTRIES - 1):
            (tmp_path / "sub" / f"{index}.bin").write_bytes(b"x")
        assert FolderMeter(SMALL_ENTRIES).measure(tmp_path) == SMALL_ENTRIES - 1
        (tmp_path / "one-more.bin").write_bytes(b"x")
        with pytest.raises(DataLimitError, match=str(SMALL_ENTRIES)):
            FolderMeter(SMALL_ENTRIES).measure(tmp_path)

    @pytest.mark.skipif(sys.platform != "win32", reason="junctions exist on Windows only")
    def test_junction_out_of_the_folder_is_not_followed(self, tmp_path: Path) -> None:
        """A junction to a folder elsewhere counts as one entry and adds no bytes."""
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "big.bin").write_bytes(b"x" * OUTSIDE_BYTES)
        root = tmp_path / "root"
        root.mkdir()
        (root / "own.bin").write_bytes(b"x" * FILE_BYTES)
        winapi = pytest.importorskip("_winapi")
        winapi.CreateJunction(str(outside), str(root / "link"))
        assert FolderMeter().measure(root) == FILE_BYTES
        with pytest.raises(DataLimitError):
            FolderMeter(1).measure(root)

    def test_unusable_entry_limits_are_refused(self) -> None:
        """``max_entries`` must lie between 1 and the declared limit."""
        for value in (0, MAX_DOWNLOADS_FOLDER_ENTRIES + 1):
            with pytest.raises(ValueError, match="max_entries"):
                FolderMeter(value)
        assert FolderMeter().max_entries == MAX_DOWNLOADS_FOLDER_ENTRIES


class TestFolderMeterWorkIsBounded:
    """Measuring a folder of many files stays quick."""

    def test_many_files_are_measured_quickly(self, tmp_path: Path) -> None:
        """Thousands of small files are added up well within a second or so."""
        for index in range(MANY_FILES):
            (tmp_path / f"{index}.bin").write_bytes(b"x")
        started = time.perf_counter()
        assert FolderMeter().measure(tmp_path) == MANY_FILES
        assert time.perf_counter() - started < MANY_FILES_SECONDS

    def test_walk_stops_at_the_entry_limit(self, tmp_path: Path) -> None:
        """A folder past the limit is refused after ``max_entries`` + 1 entries, not all."""
        for index in range(SMALL_ENTRIES * 4):
            os.mkdir(tmp_path / f"d{index}")
        with pytest.raises(DataLimitError, match=f"more than {SMALL_ENTRIES} entries"):
            FolderMeter(SMALL_ENTRIES).measure(tmp_path)
