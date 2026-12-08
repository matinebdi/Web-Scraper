import os
import struct
from pathlib import Path
from typing import Final

import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize
from PySide6.QtGui import QColor, QImage, QImageReader, QImageWriter
from pytestqt.qtbot import QtBot

from scrapelab.ui.panels.thumbnail_cache import (
    MAX_FULL_DECODE_PIXELS,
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
SUFFIXES: Final[tuple[str, ...]] = ("png", "PNG", "jpg", "JPEG", "bmp", "webp")
PICTURE_PIXELS: Final[int] = PICTURE_SIZE.width() * PICTURE_SIZE.height()
# The types Qt decodes in full before scaling, as written by the tests.
FULL_DECODE_TYPES: Final[tuple[str, ...]] = ("png", "bmp", "webp", "gif")
# Pictures exactly at the default limits, and one row taller, so just over them.
FULL_DECODE_SIDE: Final[int] = 2_000
JPEG_WIDTH: Final[int] = 8_000
JPEG_HEIGHT: Final[int] = MAX_THUMBNAIL_SOURCE_PIXELS // JPEG_WIDTH
GREY: Final[int] = 0x80
FIRST_FRAME: Final[QColor] = QColor("#ff0000")
SECOND_FRAME: Final[QColor] = QColor("#0000ff")
ANIMATED_SIZE: Final[QSize] = QSize(8, 6)
# GIF: a palette of four colours (red, blue, green, white), with 2-bit pixel codes.
GIF_PALETTE: Final[tuple[QColor, ...]] = (
    FIRST_FRAME,
    SECOND_FRAME,
    QColor("#00ff00"),
    QColor("#ffffff"),
)
GIF_SCREEN_FLAGS: Final[int] = 0xF1
GIF_MIN_CODE_SIZE: Final[int] = 2
GIF_CLEAR_CODE: Final[int] = 4
GIF_END_CODE: Final[int] = 5
GIF_CODE_BITS: Final[int] = 3
# A clear code before every two pixel codes keeps every code 3 bits long.
GIF_PIXELS_PER_CLEAR: Final[int] = 2
GIF_LOOP_FOREVER: Final[bytes] = b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"
GIF_FRAME_DELAY: Final[bytes] = b"\x21\xf9\x04\x00\x0a\x00\x00\x00"
GIF_MAX_BLOCK: Final[int] = 255
BITS_PER_BYTE: Final[int] = 8
BYTE_MASK: Final[int] = 0xFF
WEBP_ANIMATION_FLAG: Final[int] = 0x02
WEBP_FRAME_MS: Final[int] = 100
WEBP_HEADER_BYTES: Final[int] = 12
LOSSLESS_QUALITY: Final[int] = 100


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


class GifFiles:
    """Writes GIF pictures, which Qt cannot write, byte by byte.

    Every pixel is one 3-bit code and a clear code comes before every two of them, so
    the LZW table never grows: simple to write, valid for every reader.
    """

    @staticmethod
    def write(path: Path, size: QSize, frames: tuple[QColor, ...]) -> Path:
        """Write a GIF of one or more frames, each filled with one palette colour.

        Args:
            path: Where to write it; its folders are created.
            size: The picture's size in pixels.
            frames: The colour of each frame, each one of ``GIF_PALETTE``.

        Returns:
            The path written.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        palette = b"".join(bytes((c.red(), c.green(), c.blue())) for c in GIF_PALETTE)
        screen = struct.pack("<HHBBB", size.width(), size.height(), GIF_SCREEN_FLAGS, 0, 0)
        data = bytearray(b"GIF89a" + screen + palette)
        if len(frames) > 1:
            data += GIF_LOOP_FOREVER
        for colour in frames:
            data += GIF_FRAME_DELAY
            data += b"\x2c" + struct.pack("<HHHHB", 0, 0, size.width(), size.height(), 0)
            data += bytes((GIF_MIN_CODE_SIZE,))
            pixels = GifFiles._packed(size.width() * size.height(), GIF_PALETTE.index(colour))
            for start in range(0, len(pixels), GIF_MAX_BLOCK):
                block = pixels[start : start + GIF_MAX_BLOCK]
                data += bytes((len(block),)) + block
            data += b"\x00"
        path.write_bytes(bytes(data + b"\x3b"))
        return path

    @staticmethod
    def _packed(pixel_count: int, colour_code: int) -> bytes:
        """The LZW codes of one frame of one colour, packed low bit first."""
        codes: list[int] = []
        for first in range(0, pixel_count, GIF_PIXELS_PER_CLEAR):
            codes.append(GIF_CLEAR_CODE)
            codes.extend([colour_code] * min(GIF_PIXELS_PER_CLEAR, pixel_count - first))
        codes.append(GIF_END_CODE)
        packed = bytearray()
        bits = 0
        count = 0
        for code in codes:
            bits |= code << count
            count += GIF_CODE_BITS
            if count >= BITS_PER_BYTE:
                packed.append(bits & BYTE_MASK)
                bits >>= BITS_PER_BYTE
                count -= BITS_PER_BYTE
        if count:
            packed.append(bits & BYTE_MASK)
        return bytes(packed)


class AnimatedWebpFiles:
    """Writes animated WebP pictures, which Qt cannot write, from frames Qt encodes."""

    @staticmethod
    def write(path: Path, size: QSize, frames: tuple[QColor, ...]) -> Path:
        """Write an animated WebP whose frames are each filled with one colour.

        Args:
            path: Where to write it; its folders are created.
            size: The picture's size in pixels.
            frames: The colour of each frame.

        Returns:
            The path written.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        width = AnimatedWebpFiles._u24(size.width() - 1)
        height = AnimatedWebpFiles._u24(size.height() - 1)
        flags = bytes((WEBP_ANIMATION_FLAG, 0, 0, 0))
        body = bytearray(b"WEBP")
        body += AnimatedWebpFiles._chunk(b"VP8X", flags + width + height)
        body += AnimatedWebpFiles._chunk(b"ANIM", bytes(4) + struct.pack("<H", 0))
        for colour in frames:
            origin = AnimatedWebpFiles._u24(0) * 2
            timing = AnimatedWebpFiles._u24(WEBP_FRAME_MS) + b"\x00"
            frame = AnimatedWebpFiles._frame(size, colour)
            body += AnimatedWebpFiles._chunk(b"ANMF", origin + width + height + timing + frame)
        path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + bytes(body))
        return path

    @staticmethod
    def _frame(size: QSize, colour: QColor) -> bytes:
        """One frame's image chunk, taken from a single-frame WebP that Qt writes."""
        image = QImage(size, QImage.Format.Format_RGB32)
        image.fill(colour)
        encoded = QByteArray()
        buffer = QBuffer(encoded)
        assert buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        writer = QImageWriter(buffer, QByteArray(b"webp"))
        writer.setQuality(LOSSLESS_QUALITY)
        assert writer.write(image), writer.errorString()
        return bytes(encoded.data())[WEBP_HEADER_BYTES:]

    @staticmethod
    def _chunk(kind: bytes, payload: bytes) -> bytes:
        """One RIFF chunk, padded to an even length."""
        padding = b"\x00" * (len(payload) % 2)
        return kind + struct.pack("<I", len(payload)) + payload + padding

    @staticmethod
    def _u24(value: int) -> bytes:
        """A number as three bytes, low byte first."""
        return value.to_bytes(3, "little")


class LimitFiles:
    """Writes the pictures of each type for the pixel-limit checks."""

    @staticmethod
    def write(root: Path, picture_type: str, size: QSize = PICTURE_SIZE) -> Path:
        """Write a complete, valid, filled picture of one type.

        Args:
            root: The folder it is written into.
            picture_type: ``png``, ``bmp``, ``webp``, ``gif`` or ``jpg``.
            size: The picture's size in pixels.

        Returns:
            The path written.
        """
        path = root / f"limit-{size.width()}x{size.height()}.{picture_type}"
        if picture_type == "gif":
            return GifFiles.write(path, size, (FIRST_FRAME,))
        return PictureFiles.write(path, size, picture_type)

    @staticmethod
    def grey(path: Path, size: QSize, image_format: str) -> Path:
        """Write a large one-colour grey picture, which compresses to a few kilobytes.

        Args:
            path: Where to write it.
            size: The picture's size in pixels.
            image_format: Qt's name of the file type to write.

        Returns:
            The path written.
        """
        image = QImage(size, QImage.Format.Format_Grayscale8)
        image.fill(QColor(GREY, GREY, GREY))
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


class TestThumbnailCachePixelLimits:
    """Checks that complete, valid pictures are decoded up to their type's limit, never past it."""

    @pytest.mark.parametrize("picture_type", FULL_DECODE_TYPES)
    def test_full_decode_types_follow_their_own_limit(
        self, root: Path, qtbot: QtBot, picture_type: str
    ) -> None:
        """The same PNG, BMP, WebP or GIF decodes at its limit and not one pixel under it."""
        path = LimitFiles.write(root, picture_type)
        at_limit = ThumbnailCache(root, max_full_decode_pixels=PICTURE_PIXELS)
        under = ThumbnailCache(root, max_full_decode_pixels=PICTURE_PIXELS - 1)
        assert at_limit.pixmap_for(str(path)) is not None
        assert under.pixmap_for(str(path)) is None

    @pytest.mark.parametrize("picture_type", FULL_DECODE_TYPES)
    def test_full_decode_types_ignore_the_jpeg_limit(
        self, root: Path, qtbot: QtBot, picture_type: str
    ) -> None:
        """A lowered JPEG limit leaves the other types alone."""
        path = LimitFiles.write(root, picture_type)
        cache = ThumbnailCache(root, max_source_pixels=1)
        assert cache.pixmap_for(str(path)) is not None

    def test_jpeg_follows_its_own_limit(self, root: Path, qtbot: QtBot) -> None:
        """The same JPEG decodes at its limit and not under it; the other limit is not its own."""
        path = LimitFiles.write(root, "jpg")
        assert ThumbnailCache(root, max_source_pixels=PICTURE_PIXELS).pixmap_for(str(path))
        assert ThumbnailCache(root, max_source_pixels=PICTURE_PIXELS - 1).pixmap_for(
            str(path)
        ) is None
        assert ThumbnailCache(root, max_full_decode_pixels=1).pixmap_for(str(path)) is not None

    def test_png_at_the_declared_limit_decodes_and_one_row_more_does_not(
        self, cache: ThumbnailCache, root: Path
    ) -> None:
        """With the declared limit, a PNG of exactly that many pixels decodes; one row more not."""
        assert FULL_DECODE_SIDE * FULL_DECODE_SIDE == MAX_FULL_DECODE_PIXELS
        at_limit = LimitFiles.grey(root / "at.png", QSize(FULL_DECODE_SIDE, FULL_DECODE_SIDE), "png")
        over = LimitFiles.grey(root / "over.png", QSize(FULL_DECODE_SIDE, FULL_DECODE_SIDE + 1), "png")
        assert cache.pixmap_for(str(at_limit)) is not None
        assert cache.pixmap_for(str(over)) is None

    def test_jpeg_at_the_declared_limit_decodes_and_one_row_more_does_not(
        self, cache: ThumbnailCache, root: Path
    ) -> None:
        """With the declared limit, a JPEG of exactly that many pixels decodes; one row more not."""
        assert JPEG_WIDTH * JPEG_HEIGHT == MAX_THUMBNAIL_SOURCE_PIXELS
        at_limit = LimitFiles.grey(root / "at.jpg", QSize(JPEG_WIDTH, JPEG_HEIGHT), "jpeg")
        over = LimitFiles.grey(root / "over.jpg", QSize(JPEG_WIDTH, JPEG_HEIGHT + 1), "jpeg")
        assert cache.pixmap_for(str(at_limit)) is not None
        assert cache.pixmap_for(str(over)) is None

    @pytest.mark.parametrize(
        ("name", "pixels"),
        [
            ("max_source_pixels", MAX_THUMBNAIL_SOURCE_PIXELS + 1),
            ("max_source_pixels", 0),
            ("max_full_decode_pixels", MAX_FULL_DECODE_PIXELS + 1),
            ("max_full_decode_pixels", 0),
        ],
    )
    def test_limits_may_only_be_lowered(
        self, root: Path, qtbot: QtBot, name: str, pixels: int
    ) -> None:
        """A limit above the declared one, or below one pixel, is refused."""
        with pytest.raises(ValueError, match=name):
            if name == "max_source_pixels":
                ThumbnailCache(root, max_source_pixels=pixels)
            else:
                ThumbnailCache(root, max_full_decode_pixels=pixels)


class TestThumbnailCacheAnimations:
    """Checks that an animated picture gives the small picture of its first frame."""

    def test_animated_gif_gives_its_first_frame(self, cache: ThumbnailCache, root: Path) -> None:
        """A two-frame GIF, red then blue, gives a red picture."""
        path = GifFiles.write(root / "moving.gif", ANIMATED_SIZE, (FIRST_FRAME, SECOND_FRAME))
        assert QImageReader(str(path), QByteArray(b"gif")).imageCount() == 2
        picture = cache.pixmap_for(str(path))
        assert picture is not None
        assert picture.toImage().pixelColor(0, 0) == FIRST_FRAME

    def test_animated_webp_gives_its_first_frame(self, cache: ThumbnailCache, root: Path) -> None:
        """A two-frame WebP, red then blue, gives a red picture."""
        frames = (FIRST_FRAME, SECOND_FRAME)
        path = AnimatedWebpFiles.write(root / "moving.webp", ANIMATED_SIZE, frames)
        assert QImageReader(str(path), QByteArray(b"webp")).imageCount() == 2
        picture = cache.pixmap_for(str(path))
        assert picture is not None
        assert picture.toImage().pixelColor(0, 0) == FIRST_FRAME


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
