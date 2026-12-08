import os
from pathlib import Path
from typing import Final

import pytest
from PySide6.QtCore import QByteArray, QSize
from PySide6.QtGui import QColor, QImage, QImageWriter
from pytestqt.qtbot import QtBot

from scrapelab.ui.panels.thumbnail_cache import (
    MAX_PATH_TEXT_CHARS,
    MAX_THUMBNAIL_SOURCE_PIXELS,
    MAX_THUMBNAILS,
    MAX_UNREADABLE_PATHS,
    THUMBNAIL_HEIGHT,
    THUMBNAIL_MAX_WIDTH,
    ThumbnailCache,
)

PICTURE_SIZE: Final[QSize] = QSize(200, 100)
WIDE_SIZE: Final[QSize] = QSize(1_000, 50)
NARROW_SIZE: Final[QSize] = QSize(1, 400)
SVG_TEXT: Final[str] = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40">'
    '<rect width="40" height="40" fill="red"/></svg>'
)
# A PNG header that declares 10 000 x 10 000 pixels; nothing after it is valid.
HUGE_PNG_HEADER: Final[bytes] = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    + (10_000).to_bytes(4, "big")
    + (10_000).to_bytes(4, "big")
    + b"\x08\x02\x00\x00\x00\x00\x00\x00\x00"
)
SUFFIXES: Final[tuple[str, ...]] = ("png", "PNG", "jpg", "JPEG", "bmp", "webp")


class PictureFiles:
    """Writes test pictures with ``QImage`` into a test's folder."""

    @staticmethod
    def write(path: Path, size: QSize = PICTURE_SIZE, image_format: str = "png") -> Path:
        """Write a filled picture of one size.

        Args:
            path: Where to write it; its folders are created.
            size: The picture's size in pixels.
            image_format: Qt's name of the file type to write.

        Returns:
            The path written.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        image = QImage(size, QImage.Format.Format_RGB32)
        image.fill(QColor("#2E8B57"))
        writer = QImageWriter(str(path), QByteArray(image_format.encode("ascii")))
        assert writer.write(image), writer.errorString()
        return path


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """Hand a test the downloads folder, inside its own folder.

    Args:
        tmp_path: The test's own folder.

    Returns:
        The downloads folder, created.
    """
    folder = tmp_path / "downloads"
    folder.mkdir()
    return folder


@pytest.fixture
def cache(root: Path, qtbot: QtBot) -> ThumbnailCache:
    """Hand a test an empty cache for the downloads folder.

    Args:
        root: The downloads folder.
        qtbot: pytest-qt's helper; asking for it makes sure the application exists.

    Returns:
        The cache.
    """
    return ThumbnailCache(root)


class TestThumbnailCachePictures:
    """Checks the small pictures made from readable files inside the root."""

    @pytest.mark.parametrize("suffix", SUFFIXES)
    def test_picture_inside_the_root_gives_a_thumbnail(
        self, cache: ThumbnailCache, root: Path, suffix: str
    ) -> None:
        """Every allowed type, in any letter case, gives a picture 64 high, width in proportion."""
        image_format = "jpg" if suffix.lower() in ("jpg", "jpeg") else suffix.lower()
        path = PictureFiles.write(root / "set" / f"cover.{suffix}", image_format=image_format)
        picture = cache.pixmap_for(str(path))
        assert picture is not None
        assert picture.height() == THUMBNAIL_HEIGHT
        assert picture.width() == 2 * THUMBNAIL_HEIGHT

    def test_wide_picture_is_fitted_inside_the_box(self, cache: ThumbnailCache, root: Path) -> None:
        """A banner is at most ``THUMBNAIL_MAX_WIDTH`` wide and keeps its proportions."""
        path = PictureFiles.write(root / "banner.png", WIDE_SIZE)
        picture = cache.pixmap_for(str(path))
        assert picture is not None
        assert picture.width() == THUMBNAIL_MAX_WIDTH
        assert 1 <= picture.height() < THUMBNAIL_HEIGHT

    def test_narrow_picture_is_at_least_one_pixel_wide(
        self, cache: ThumbnailCache, root: Path
    ) -> None:
        """A one-pixel-wide picture still gives a picture one pixel wide."""
        path = PictureFiles.write(root / "line.png", NARROW_SIZE)
        picture = cache.pixmap_for(str(path))
        assert picture is not None
        assert (picture.width(), picture.height()) == (1, THUMBNAIL_HEIGHT)

    def test_same_path_gives_the_kept_picture(self, cache: ThumbnailCache, root: Path) -> None:
        """A second question is answered from the cache, even once the file is gone."""
        path = PictureFiles.write(root / "cover.png")
        first = cache.pixmap_for(str(path))
        path.unlink()
        second = cache.pixmap_for(str(path))
        assert first is not None and second is not None
        assert second.cacheKey() == first.cacheKey()

    def test_clear_forgets_pictures_and_failures(self, cache: ThumbnailCache, root: Path) -> None:
        """After ``clear`` a gone file gives nothing, and a file that has appeared is read."""
        kept = PictureFiles.write(root / "kept.png")
        late = root / "late.png"
        assert cache.pixmap_for(str(kept)) is not None
        assert cache.pixmap_for(str(late)) is None
        kept.unlink()
        PictureFiles.write(late)
        cache.clear()
        assert cache.pixmap_for(str(kept)) is None
        assert cache.pixmap_for(str(late)) is not None

    def test_at_most_max_thumbnails_are_kept(self, cache: ThumbnailCache, root: Path) -> None:
        """Past ``MAX_THUMBNAILS`` the picture used longest ago is forgotten, not the rest."""
        paths = [
            PictureFiles.write(root / f"p{number}.png", QSize(4, 2))
            for number in range(MAX_THUMBNAILS + 1)
        ]
        for path in paths[:MAX_THUMBNAILS]:
            assert cache.pixmap_for(str(path)) is not None
        assert cache.pixmap_for(str(paths[0])) is not None
        assert cache.pixmap_for(str(paths[MAX_THUMBNAILS])) is not None
        paths[0].unlink()
        paths[1].unlink()
        assert cache.pixmap_for(str(paths[0])) is not None
        assert cache.pixmap_for(str(paths[1])) is None


class TestThumbnailCacheRefusals:
    """Checks every rule that makes a text give no picture, and that none raises."""

    def test_file_outside_the_root_is_not_read(
        self, cache: ThumbnailCache, tmp_path: Path, root: Path
    ) -> None:
        """A picture beside the root, also reached through ``..``, gives nothing."""
        outside = PictureFiles.write(tmp_path / "elsewhere" / "cover.png")
        assert cache.pixmap_for(str(outside)) is None
        climbing = root / ".." / "elsewhere" / "cover.png"
        assert cache.may_be_picture(str(climbing))
        assert cache.pixmap_for(str(climbing)) is None

    def test_root_with_a_similar_name_is_outside(
        self, cache: ThumbnailCache, tmp_path: Path
    ) -> None:
        """``downloads-other`` starts like ``downloads`` but is another folder."""
        other = PictureFiles.write(tmp_path / "downloads-other" / "cover.png")
        assert not cache.may_be_picture(str(other))
        assert cache.pixmap_for(str(other)) is None

    def test_link_out_of_the_root_is_not_followed(
        self, cache: ThumbnailCache, tmp_path: Path, root: Path
    ) -> None:
        """A link inside the root to a picture outside it gives nothing."""
        target = PictureFiles.write(tmp_path / "outside_folder" / "outside.png")
        link = root / "link.png"
        try:
            link.symlink_to(target)
        except OSError:
            pytest.skip("this system does not let the test make a symbolic link")
        assert cache.pixmap_for(str(link)) is None

    def test_relative_path_gives_nothing(self, cache: ThumbnailCache, root: Path) -> None:
        """Only an absolute path can be a saved picture."""
        PictureFiles.write(root / "cover.png")
        assert not cache.may_be_picture("cover.png")
        assert cache.pixmap_for("cover.png") is None

    @pytest.mark.parametrize("name", ["drawing.svg", "drawing.SVG", "notes.txt", "cover.png.exe"])
    def test_other_types_are_never_read(self, cache: ThumbnailCache, root: Path, name: str) -> None:
        """SVG and every other name ending give nothing, whatever the file holds."""
        path = root / name
        path.write_text(SVG_TEXT, encoding="utf-8")
        assert not cache.may_be_picture(str(path))
        assert cache.pixmap_for(str(path)) is None

    def test_svg_named_as_png_is_not_decoded(self, cache: ThumbnailCache, root: Path) -> None:
        """An SVG file named ``.png`` is read by the PNG reader only, which refuses it."""
        path = root / "drawing.png"
        path.write_text(SVG_TEXT, encoding="utf-8")
        assert cache.may_be_picture(str(path))
        assert cache.pixmap_for(str(path)) is None

    def test_broken_file_gives_nothing(self, cache: ThumbnailCache, root: Path) -> None:
        """A file that is not a picture at all, or an empty one, gives nothing and never raises."""
        broken = root / "broken.jpg"
        broken.write_bytes(b"not a picture")
        empty = root / "empty.png"
        empty.write_bytes(b"")
        assert cache.pixmap_for(str(broken)) is None
        assert cache.pixmap_for(str(empty)) is None

    def test_picture_declaring_too_many_pixels_is_not_decoded(
        self, cache: ThumbnailCache, root: Path
    ) -> None:
        """A PNG that declares 100 million pixels is refused from its size alone."""
        assert 10_000 * 10_000 > MAX_THUMBNAIL_SOURCE_PIXELS
        path = root / "huge.png"
        path.write_bytes(HUGE_PNG_HEADER)
        assert cache.pixmap_for(str(path)) is None

    def test_folder_and_missing_file_give_nothing(self, cache: ThumbnailCache, root: Path) -> None:
        """A folder with a picture's name, the root itself and a missing file give nothing."""
        (root / "folder.png").mkdir()
        assert cache.pixmap_for(str(root / "folder.png")) is None
        assert cache.pixmap_for(str(root)) is None
        assert cache.pixmap_for(str(root / "missing.png")) is None

    def test_failure_is_remembered(self, cache: ThumbnailCache, root: Path) -> None:
        """A text that gave nothing is not tried again, even once a picture is there."""
        path = root / "late.png"
        assert cache.pixmap_for(str(path)) is None
        PictureFiles.write(path)
        assert cache.pixmap_for(str(path)) is None

    def test_remembered_failures_are_bounded(self, cache: ThumbnailCache, root: Path) -> None:
        """Past ``MAX_UNREADABLE_PATHS`` the oldest failure is forgotten and tried again."""
        first = root / "first.png"
        assert cache.pixmap_for(str(first)) is None
        for number in range(MAX_UNREADABLE_PATHS):
            assert cache.pixmap_for(str(root / f"missing-{number}.png")) is None
        PictureFiles.write(first)
        assert cache.pixmap_for(str(first)) is not None

    def test_overlong_and_blank_texts_give_nothing(self, cache: ThumbnailCache, root: Path) -> None:
        """A blank text, and one longer than ``MAX_PATH_TEXT_CHARS``, are no pictures."""
        overlong = os.path.join(str(root), "a" * MAX_PATH_TEXT_CHARS + ".png")
        for text in ("", overlong):
            assert not cache.may_be_picture(text)
            assert cache.pixmap_for(text) is None


class TestThumbnailCacheTextCheck:
    """Checks ``may_be_picture``, the check that reads nothing from the disk."""

    def test_absolute_picture_path_under_the_root_may_be_one(
        self, cache: ThumbnailCache, root: Path
    ) -> None:
        """The path of a file that does not even exist passes, since nothing is read."""
        assert cache.may_be_picture(str(root / "set" / "never-written.JPG"))

    def test_web_address_is_not_a_picture(self, cache: ThumbnailCache) -> None:
        """An address ending in ``.png`` is not a path under the root."""
        assert not cache.may_be_picture("https://example.com/a.png")
