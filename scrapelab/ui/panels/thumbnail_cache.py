import os
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Final

from PySide6.QtCore import QSize
from PySide6.QtGui import QImageReader, QPixmap

THUMBNAIL_HEIGHT: Final[int] = 64
THUMBNAIL_MAX_WIDTH: Final[int] = 128
MAX_THUMBNAILS: Final[int] = 200
# Largest JPEG decoded: Qt's JPEG reader scales while decoding, so the cost stays small.
MAX_THUMBNAIL_SOURCE_PIXELS: Final[int] = 40_000_000
# Largest PNG, GIF, WebP or BMP decoded: these are decoded at full size, then scaled, on
# the window's thread while a table paints. Measured: under 0.08 s each at this size.
MAX_FULL_DECODE_PIXELS: Final[int] = 4_000_000
# Qt's readers that decode straight to the asked size; every other one decodes in full.
SCALED_DECODE_FORMATS: Final[frozenset[bytes]] = frozenset({b"jpeg"})
MAX_UNREADABLE_PATHS: Final[int] = 2_000
MAX_PATH_TEXT_CHARS: Final[int] = 4_096
# Qt's reader for each picture type; never chosen from the file's content, so a file
# that only claims to be a picture is read by that reader or not at all.
PICTURE_FORMATS: Final[Mapping[str, bytes]] = MappingProxyType(
    {
        ".png": b"png",
        ".jpg": b"jpeg",
        ".jpeg": b"jpeg",
        ".gif": b"gif",
        ".webp": b"webp",
        ".bmp": b"bmp",
    }
)
PICTURE_SUFFIXES: Final[tuple[str, ...]] = tuple(PICTURE_FORMATS)


class ThumbnailCache:
    """Makes and keeps the small pictures shown in tables.

    A cell's text gives a picture only when every rule holds:

    - it is an absolute path written under the root folder, no longer than
      ``MAX_PATH_TEXT_CHARS``, whose name ends in a raster picture type (``png``,
      ``jpg``, ``jpeg``, ``gif``, ``webp`` or ``bmp``, in any letter case);
    - resolved, following ``..`` and links, it still lies strictly inside the root and
      still has such a name, and it is a file;
    - Qt's reader for that type, never one guessed from the content (so never SVG),
      declares a valid size before anything is decoded, of at most
      ``MAX_THUMBNAIL_SOURCE_PIXELS`` pixels for a JPEG and at most
      ``MAX_FULL_DECODE_PIXELS`` for any other type;
    - the reader decodes it to the thumbnail size: ``THUMBNAIL_HEIGHT`` pixels high,
      with the width in proportion, at least 1 and at most ``THUMBNAIL_MAX_WIDTH``; a
      picture wider than that box is fitted inside it, so it is less high.

    The JPEG reader decodes at the small size directly, so a large JPEG costs little.
    For PNG, GIF, WebP and BMP Qt decodes the whole picture, then scales it, on the
    window's thread while a table paints; their much lower pixel limit is what keeps
    that short. Only the first frame of an animated GIF or WebP is decoded.

    At most ``MAX_THUMBNAILS`` pictures are kept; making one more forgets the one used
    longest ago. A text that gave no picture is remembered, at most
    ``MAX_UNREADABLE_PATHS`` of them, so it is not tried again until ``clear()``.
    Nothing here raises for a bad file: it simply gives no picture.
    """

    def __init__(
        self,
        root: Path,
        max_source_pixels: int = MAX_THUMBNAIL_SOURCE_PIXELS,
        max_full_decode_pixels: int = MAX_FULL_DECODE_PIXELS,
    ) -> None:
        """Create an empty cache for the pictures inside one folder.

        The pixel limits default to the declared ones; tests pass smaller ones.

        Args:
            root: The folder pictures are read from, the downloads folder; it need not
                exist yet.
            max_source_pixels: Most pixels a JPEG may declare, from 1 to
                ``MAX_THUMBNAIL_SOURCE_PIXELS``.
            max_full_decode_pixels: Most pixels a PNG, GIF, WebP or BMP may declare,
                from 1 to ``MAX_FULL_DECODE_PIXELS``.

        Raises:
            ValueError: If a limit is out of its range or ``root`` cannot be resolved.
        """
        if not 1 <= max_source_pixels <= MAX_THUMBNAIL_SOURCE_PIXELS:
            raise ValueError(
                f"max_source_pixels must be between 1 and {MAX_THUMBNAIL_SOURCE_PIXELS}"
            )
        if not 1 <= max_full_decode_pixels <= MAX_FULL_DECODE_PIXELS:
            raise ValueError(
                f"max_full_decode_pixels must be between 1 and {MAX_FULL_DECODE_PIXELS}"
            )
        try:
            resolved = root.resolve()
        except (OSError, RuntimeError) as error:
            raise ValueError(f"picture folder {root} cannot be resolved") from error
        self._root: Final[Path] = resolved
        self._max_source_pixels: Final[int] = max_source_pixels
        self._max_full_decode_pixels: Final[int] = max_full_decode_pixels
        self._prefix: Final[str] = os.path.normcase(os.path.join(resolved, ""))
        self._pictures: Final[dict[str, QPixmap]] = {}
        self._unreadable: Final[dict[str, None]] = {}

    def may_be_picture(self, path_text: str) -> bool:
        """Tell, from the text alone, whether a cell could hold the path of a saved picture.

        Nothing is read from the disk, so a table can ask this for every cell.

        Args:
            path_text: The text of a cell.

        Returns:
            Whether the text is an absolute path written under the root, no longer than
            ``MAX_PATH_TEXT_CHARS``, with a raster picture name.
        """
        if not path_text or len(path_text) > MAX_PATH_TEXT_CHARS:
            return False
        if not path_text.lower().endswith(PICTURE_SUFFIXES):
            return False
        return os.path.normcase(path_text).startswith(self._prefix)

    def pixmap_for(self, path_text: str) -> QPixmap | None:
        """Give the small picture for a cell's text.

        Args:
            path_text: The text of a cell, usually the path of a saved file.

        Returns:
            The small picture, or ``None`` when the text is not the path of a readable
            picture inside the root under the rules of the class.
        """
        kept = self._pictures.pop(path_text, None)
        if kept is not None:
            self._pictures[path_text] = kept
            return kept
        if not self.may_be_picture(path_text) or path_text in self._unreadable:
            return None
        picture = self._read(path_text)
        if picture is None:
            self._remember_unreadable(path_text)
            return None
        if len(self._pictures) >= MAX_THUMBNAILS:
            del self._pictures[next(iter(self._pictures))]
        self._pictures[path_text] = picture
        return picture

    def clear(self) -> None:
        """Forget every picture and every text that gave none."""
        self._pictures.clear()
        self._unreadable.clear()

    def _read(self, path_text: str) -> QPixmap | None:
        """Read one picture at the thumbnail size, or give ``None`` under any rule of the class."""
        path = self._confined(path_text)
        if path is None:
            return None
        picture_format = PICTURE_FORMATS[path.suffix.lower()]
        reader = QImageReader(str(path), picture_format)
        reader.setAutoDetectImageFormat(False)
        size = reader.size()
        if not size.isValid() or size.width() < 1 or size.height() < 1:
            return None
        if size.width() * size.height() > self._pixel_limit(picture_format):
            return None
        reader.setScaledSize(self._thumbnail_size(size))
        # One read() decodes one frame: an animated GIF or WebP gives its first only.
        image = reader.read()
        if image.isNull():
            return None
        picture = QPixmap.fromImage(image)
        return None if picture.isNull() else picture

    def _pixel_limit(self, picture_format: bytes) -> int:
        """The most pixels a picture of this Qt format may declare to be decoded."""
        if picture_format in SCALED_DECODE_FORMATS:
            return self._max_source_pixels
        return self._max_full_decode_pixels

    def _confined(self, path_text: str) -> Path | None:
        """The resolved path of a picture file strictly inside the root, or ``None``."""
        try:
            resolved = Path(path_text).resolve()
        except (OSError, RuntimeError, ValueError):
            return None
        if resolved == self._root or not resolved.is_relative_to(self._root):
            return None
        if resolved.suffix.lower() not in PICTURE_FORMATS:
            return None
        try:
            is_file = resolved.is_file()
        except OSError:
            return None
        return resolved if is_file else None

    @staticmethod
    def _thumbnail_size(size: QSize) -> QSize:
        """The size a picture is decoded at: the thumbnail height, or less for a wide one."""
        width = round(size.width() * THUMBNAIL_HEIGHT / size.height())
        if width <= THUMBNAIL_MAX_WIDTH:
            return QSize(max(1, width), THUMBNAIL_HEIGHT)
        height = round(size.height() * THUMBNAIL_MAX_WIDTH / size.width())
        return QSize(THUMBNAIL_MAX_WIDTH, max(1, height))

    def _remember_unreadable(self, path_text: str) -> None:
        """Note a text that gave no picture, forgetting the oldest one when the list is full."""
        if len(self._unreadable) >= MAX_UNREADABLE_PATHS:
            del self._unreadable[next(iter(self._unreadable))]
        self._unreadable[path_text] = None
