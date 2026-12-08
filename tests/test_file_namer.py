from typing import Final

import pytest

from scrapelab.core.downloads.file_namer import (
    CONTENT_TYPE_EXTENSIONS,
    MAX_NAMES,
    SAFE_EXTENSIONS,
    FileNamer,
)
from scrapelab.core.limits import FILE_NAME_MAX_CHARS
from scrapelab.core.models import RESERVED_FILE_NAMES

SITE: Final[str] = "http://127.0.0.1:8000"
SAFE_CHARACTERS: Final[frozenset[str]] = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
)


class TestFileNamer:
    """Behaviour of FileNamer: safe, short and unique names for downloaded files."""

    def test_name_keeps_the_last_part_and_its_extension(self) -> None:
        """The last part of the path is the name, with its extension in lower case."""
        assert FileNamer().name_for(f"{SITE}/files/Photo.PNG?size=2#top", "") == "Photo.png"

    def test_extension_comes_from_the_content_type_when_the_address_has_none(self) -> None:
        """Without an extension in the address, the content type gives it, parameters ignored."""
        namer = FileNamer()
        assert namer.name_for(f"{SITE}/picture", "image/png") == "picture.png"
        assert namer.name_for(f"{SITE}/report", "Application/PDF; name=x") == "report.pdf"
        assert namer.name_for(f"{SITE}/data", "text/csv; charset=utf-8") == "data.csv"

    def test_unknown_content_type_gives_bin(self) -> None:
        """A content type the table does not know, or none at all, gives ``.bin``."""
        namer = FileNamer()
        assert namer.name_for(f"{SITE}/blob", "application/x-unknown") == "blob.bin"
        assert namer.name_for(f"{SITE}/other", "") == "other.bin"

    def test_long_or_odd_extension_is_not_taken_from_the_address(self) -> None:
        """Only one to eight letters or digits after the last dot count as an extension."""
        namer = FileNamer()
        assert namer.name_for(f"{SITE}/a.verylongext", "image/gif") == "a.verylongext.gif"
        assert namer.name_for(f"{SITE}/b.tar%20gz", "application/zip") == "b.tar_gz.zip"

    def test_unsafe_characters_are_replaced(self) -> None:
        """Spaces, angle brackets, question marks and the like become one underscore per run."""
        name = FileNamer().name_for(f"{SITE}/files/we%20ird%3Cname%3E%3F%2A.png", "")
        assert name == "we_ird_name_.png"

    def test_decoded_separators_never_reach_the_name(self) -> None:
        """Encoded slashes and dots in the last part cannot make the name leave its folder."""
        name = FileNamer().name_for(f"{SITE}/a/..%2F..%5C..%2Fevil.png", "")
        assert set(name) <= SAFE_CHARACTERS
        assert not name.startswith(".")
        assert name.endswith("evil.png")

    def test_name_never_starts_with_a_dot(self) -> None:
        """A hidden-looking name loses its leading dots."""
        namer = FileNamer()
        assert namer.name_for(f"{SITE}/..config.json", "") == "config.json"
        assert namer.name_for(f"{SITE}/.hidden", "text/plain") == "hidden.txt"

    @pytest.mark.parametrize(
        ("last_part", "expected"),
        [
            ("evil.exe", "evil.exe.bin"),
            ("shortcut.lnk", "shortcut.lnk.bin"),
            ("file.url", "file.url.bin"),
            ("desktop.ini", "desktop.ini.bin"),
            ("x.scf", "x.scf.bin"),
            ("x.library-ms", "x.library-ms.bin"),
            ("run.BAT", "run.BAT.bin"),
            ("setup.msi", "setup.msi.bin"),
            ("script.ps1", "script.ps1.bin"),
            ("page.hta", "page.hta.bin"),
            ("photo.png%3Aevil.exe", "photo.png_evil.exe.bin"),
            ("evil.exe.", "evil.exe.bin"),
            ("CON.exe", "_CON.exe.bin"),
        ],
    )
    def test_extensions_off_the_safe_list_end_in_bin(self, last_part: str, expected: str) -> None:
        """An extension Windows might run or follow stays in the name as text, before ``.bin``."""
        assert FileNamer().name_for(f"{SITE}/files/{last_part}", "") == expected

    def test_untrusted_extension_takes_a_safe_one_from_the_content_type(self) -> None:
        """When the content type names a safe extension, it ends the name instead of ``.bin``."""
        namer = FileNamer()
        assert namer.name_for(f"{SITE}/evil.exe", "image/png") == "evil.exe.png"
        assert namer.name_for(f"{SITE}/desktop.ini", "text/plain; charset=utf-8") == (
            "desktop.ini.txt"
        )
        assert namer.name_for(f"{SITE}/shortcut.lnk", "application/x-msdownload") == (
            "shortcut.lnk.bin"
        )

    def test_safe_extensions_are_kept_in_lower_case(self) -> None:
        """Every extension on the list is kept from the address as it is today."""
        namer = FileNamer()
        for extension in sorted(SAFE_EXTENSIONS):
            name = namer.name_for(f"{SITE}/f/data.{extension.upper()}", "")
            assert name.endswith(f".{extension}")
            assert name.count(".") == 1

    def test_every_content_type_extension_is_on_the_safe_list(self) -> None:
        """The content-type table never gives an extension the allow-list would refuse."""
        assert set(CONTENT_TYPE_EXTENSIONS.values()) <= SAFE_EXTENSIONS

    def test_hostile_names_differing_in_case_are_still_unique(self) -> None:
        """``EVIL.EXE`` and ``evil.exe`` would be one file on Windows, so they differ here."""
        namer = FileNamer()
        assert namer.name_for(f"{SITE}/evil.exe", "") == "evil.exe.bin"
        assert namer.name_for(f"{SITE}/x/EVIL.EXE", "") == "EVIL.EXE-2.bin"

    def test_long_hostile_name_is_cut_and_still_ends_in_bin(self) -> None:
        """The length limit holds, and the safe ending survives the cut."""
        name = FileNamer().name_for(f"{SITE}/{'x' * 300}.exe", "")
        assert len(name) <= FILE_NAME_MAX_CHARS
        assert name.endswith(".bin")

    def test_empty_last_part_becomes_file(self) -> None:
        """An address that ends in a slash, or holds only unsafe characters, is named ``file``."""
        namer = FileNamer()
        assert namer.name_for(f"{SITE}/folder/", "image/jpeg") == "file.jpg"
        assert namer.name_for(f"{SITE}/%E2%82%AC.png", "") == "file.png"

    @pytest.mark.parametrize("device", ["CON", "nul", "Com1", "LPT9", "aux"])
    def test_device_names_are_never_given(self, device: str) -> None:
        """A name Windows reads as a device, with or without an extension, gets an underscore."""
        namer = FileNamer()
        first = namer.name_for(f"{SITE}/{device}.png", "")
        second = namer.name_for(f"{SITE}/{device}", "text/plain")
        third = namer.name_for(f"{SITE}/{device}.tar.gz", "")
        for name in (first, second, third):
            assert name.split(".", 1)[0].upper() not in RESERVED_FILE_NAMES
            assert name.startswith("_")

    def test_long_name_is_cut_and_keeps_its_extension(self) -> None:
        """A name longer than ``FILE_NAME_MAX_CHARS`` is cut before its extension."""
        namer = FileNamer()
        first = namer.name_for(f"{SITE}/{'x' * 300}.jpeg", "")
        second = namer.name_for(f"{SITE}/{'x' * 300}.jpeg", "")
        assert len(first) <= FILE_NAME_MAX_CHARS
        assert len(second) <= FILE_NAME_MAX_CHARS
        assert first.endswith(".jpeg")
        assert second.endswith("-2.jpeg")

    def test_repeated_names_get_numbers(self) -> None:
        """Different addresses with the same last part get ``-2``, ``-3`` before the extension."""
        namer = FileNamer()
        names = [
            namer.name_for(f"{SITE}/a/photo.png", ""),
            namer.name_for(f"{SITE}/b/photo.png", ""),
            namer.name_for(f"{SITE}/c/photo.png", ""),
        ]
        assert names == ["photo.png", "photo-2.png", "photo-3.png"]

    def test_names_are_compared_without_letter_case(self) -> None:
        """``Photo.png`` and ``photo.PNG`` would be one file on Windows, so they differ here."""
        namer = FileNamer()
        assert namer.name_for(f"{SITE}/Photo.png", "") == "Photo.png"
        assert namer.name_for(f"{SITE}/photo.PNG", "") == "photo-2.png"

    def test_same_address_twice_gets_a_new_name(self) -> None:
        """Every call gives a name of its own, also for the same address."""
        namer = FileNamer()
        url = f"{SITE}/files/report.pdf"
        assert namer.name_for(url, "") != namer.name_for(url, "")

    def test_number_after_a_taken_number_is_found(self) -> None:
        """A name already taken by another address with a number is skipped over."""
        namer = FileNamer()
        assert namer.name_for(f"{SITE}/photo-2.png", "") == "photo-2.png"
        assert namer.name_for(f"{SITE}/photo.png", "") == "photo.png"
        assert namer.name_for(f"{SITE}/x/photo.png", "") == "photo-3.png"

    def test_unreadable_address_still_gets_a_name(self) -> None:
        """An address that cannot be split is named from its content type alone."""
        assert FileNamer().name_for("http://[::1", "image/png") == "file.png"

    def test_more_than_the_declared_names_are_refused(self) -> None:
        """One namer serves one download and gives at most ``MAX_NAMES`` names."""
        namer = FileNamer()
        for number in range(MAX_NAMES):
            namer.name_for(f"{SITE}/{number}.png", "")
        with pytest.raises(RuntimeError, match=str(MAX_NAMES)):
            namer.name_for(f"{SITE}/one-more.png", "")
