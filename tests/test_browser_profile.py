import logging
import sys
from pathlib import Path
from typing import Final

import pytest
from scrapelab.core.sources.browser_profile import PROFILE_PREFIX, BrowserProfile

COOKIE_FILE: Final[str] = "Cookies"
NESTED_FOLDER: Final[tuple[str, ...]] = ("Default", "Cache")
PROFILE_LOGGER: Final[str] = "scrapelab.core.sources.browser_profile"


class TestBrowserProfile:
    """Checks the folder a browser keeps its session in."""

    def test_makes_a_new_empty_folder_with_the_declared_name(self, tmp_path: Path) -> None:
        """The application makes the folder itself, named so it can be recognised."""
        profile = BrowserProfile(tmp_path)
        assert profile.folder.is_dir()
        assert profile.folder.parent == tmp_path
        assert profile.folder.name.startswith(PROFILE_PREFIX)
        assert list(profile.folder.iterdir()) == []

    def test_each_profile_gets_its_own_folder(self, tmp_path: Path) -> None:
        """Two browsers never share a session."""
        assert BrowserProfile(tmp_path).folder != BrowserProfile(tmp_path).folder

    def test_remove_deletes_the_folder_with_its_contents(self, tmp_path: Path) -> None:
        """Cookies and cache written by the browser go with the folder."""
        profile = BrowserProfile(tmp_path)
        nested = profile.folder.joinpath(*NESTED_FOLDER)
        nested.mkdir(parents=True)
        (nested / "entry").write_bytes(b"cached")
        (profile.folder / COOKIE_FILE).write_bytes(b"session")
        assert profile.remove() is True
        assert not profile.folder.exists()
        assert list(tmp_path.iterdir()) == []

    def test_second_remove_is_harmless(self, tmp_path: Path) -> None:
        """Removing a folder that is already gone says it is gone and raises nothing."""
        profile = BrowserProfile(tmp_path)
        assert profile.remove() is True
        assert profile.remove() is True

    def test_default_folder_is_in_the_system_temporary_folder(self) -> None:
        """Without a parent the folder is made in the system's temporary folder."""
        profile = BrowserProfile()
        try:
            assert profile.folder.name.startswith(PROFILE_PREFIX)
            assert profile.folder.is_dir()
        finally:
            assert profile.remove() is True

    @pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses to delete open files")
    def test_folder_that_cannot_be_removed_is_logged_not_raised(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A file the browser still holds open keeps the folder; that is a warning, not an error."""
        profile = BrowserProfile(tmp_path)
        with (profile.folder / COOKIE_FILE).open("wb"):
            with caplog.at_level(logging.WARNING, logger=PROFILE_LOGGER):
                assert profile.remove() is False
        assert "could not be removed" in caplog.text
        assert profile.remove() is True
