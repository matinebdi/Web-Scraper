import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final
from urllib.parse import unquote, urlsplit

from scrapelab.core.limits import FILE_NAME_MAX_CHARS, MAX_DOWNLOAD_FILES
from scrapelab.core.models import RESERVED_FILE_NAMES

MAX_NAMES: Final[int] = MAX_DOWNLOAD_FILES
UNSAFE_NAME_CHARS: Final[re.Pattern[str]] = re.compile(r"[^A-Za-z0-9._-]+")
ADDRESS_EXTENSION: Final[re.Pattern[str]] = re.compile(r"\.([A-Za-z0-9]{1,8})$")
NAME_EDGES: Final[str] = ".-"
UNSAFE_REPLACEMENT: Final[str] = "_"
DEVICE_MARK: Final[str] = "_"
DEFAULT_STEM: Final[str] = "file"
DEFAULT_EXTENSION: Final[str] = "bin"
EXTENSION_MARK: Final[str] = "."
# Extensions of data files that Windows opens with a viewer or an editor, never runs or
# follows. Any other extension, such as exe, lnk, url, ini, scf or bat, is kept only as
# part of the name, which then ends in an extension from this list or in .bin.
SAFE_EXTENSIONS: Final[frozenset[str]] = frozenset(
    {
        # pictures
        "png", "jpg", "jpeg", "gif", "webp", "avif", "bmp", "ico", "tif", "tiff", "svg",
        # documents
        "pdf", "txt", "md", "csv", "tsv", "json", "xml", "yaml", "yml", "rtf",
        "doc", "docx", "xls", "xlsx", "ppt", "pptx", "odt", "ods", "odp", "epub",
        # archives
        "zip", "gz", "tar", "tgz", "bz2", "xz", "7z", "rar",
        # audio and video
        "mp3", "m4a", "ogg", "wav", "flac", "mp4", "webm", "mov", "avi", "mkv",
        # fonts
        "woff", "woff2", "ttf", "otf",
    }
)
CONTENT_TYPE_EXTENSIONS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "image/png": "png",
        "image/jpeg": "jpg",
        "image/pjpeg": "jpg",
        "image/gif": "gif",
        "image/webp": "webp",
        "image/avif": "avif",
        "image/svg+xml": "svg",
        "image/bmp": "bmp",
        "image/x-icon": "ico",
        "image/vnd.microsoft.icon": "ico",
        "image/tiff": "tif",
        "application/pdf": "pdf",
        "text/csv": "csv",
        "application/json": "json",
        "application/ld+json": "json",
        "text/plain": "txt",
        "text/markdown": "md",
        "application/xml": "xml",
        "text/xml": "xml",
        "application/zip": "zip",
        "application/gzip": "gz",
        "application/x-gzip": "gz",
        "application/x-tar": "tar",
        "application/msword": "doc",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
        "application/vnd.ms-excel": "xls",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
        "application/vnd.ms-powerpoint": "ppt",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
        "audio/mpeg": "mp3",
        "audio/ogg": "ogg",
        "audio/wav": "wav",
        "video/mp4": "mp4",
        "video/webm": "webm",
        "font/woff": "woff",
        "font/woff2": "woff2",
    }
)


class FileNamer:
    """Gives each downloaded file a safe name that is unique within one download.

    The name starts from the last part of the address's path, percent-decoded, with
    every run of characters other than ASCII letters, digits, hyphens, underscores and
    dots replaced by one underscore, so it can never hold a folder separator. Dots and
    hyphens are taken off both ends, so a name never starts with a dot and never ends
    with one, which Windows would drop. A result without a letter or digit becomes
    ``file``.

    The extension is the address's own, in lower case, when it is one to eight ASCII
    letters or digits and in ``SAFE_EXTENSIONS``, the data files Windows never runs or
    follows. Any other extension is not trusted: it stays in the name as text, and the
    name ends in the extension ``CONTENT_TYPE_EXTENSIONS`` gives for the content type,
    or else in ``bin`` (``evil.exe`` becomes ``evil.exe.bin``, ``desktop.ini`` becomes
    ``desktop.ini.bin``). An address without an extension gets one the same way. A name
    whose part before the first dot is a device name
    Windows reserves (``CON``, ``NUL``, ``COM1``...) gets an underscore in front. The
    whole name is at most ``FILE_NAME_MAX_CHARS`` long; a longer one is cut before its
    extension.

    Names are compared without regard to letter case, as Windows does. A name that was
    given already in this download gets a number before its extension: ``photo.png``,
    ``photo-2.png``, ``photo-3.png``. One namer serves one download and gives at most
    ``MAX_NAMES`` names.
    """

    def __init__(self) -> None:
        """Create a namer that has given no name yet."""
        self._given: Final[set[str]] = set()

    def name_for(self, url: str, content_type: str) -> str:
        """Give the name for the file at an address.

        Args:
            url: Absolute address the file was downloaded from.
            content_type: The answer's Content-Type header, possibly with parameters or
                empty; used only when the address has no extension in
                ``SAFE_EXTENSIONS``.

        Returns:
            A file name without any folder, unique within this namer. A second call with
            the same address gives a new name.

        Raises:
            RuntimeError: If ``MAX_NAMES`` names were given already.
        """
        if len(self._given) >= MAX_NAMES:
            raise RuntimeError(f"a download names at most {MAX_NAMES} files")
        segment = self._last_segment(url)
        found = ADDRESS_EXTENSION.search(segment)
        if found is not None and found.group(1).lower() in SAFE_EXTENSIONS:
            stem, extension = segment[: found.start()], found.group(1).lower()
        else:
            stem, extension = segment, self._extension_for(content_type)
        cleaned = UNSAFE_NAME_CHARS.sub(UNSAFE_REPLACEMENT, stem).strip(NAME_EDGES)
        if not any(char.isalnum() for char in cleaned):
            cleaned = ""
        for number in range(1, MAX_NAMES + 2):
            name = self._candidate(cleaned, extension, number)
            if name.lower() not in self._given:
                self._given.add(name.lower())
                return name
        raise RuntimeError(f"no free name among {MAX_NAMES + 1} candidates")

    def _last_segment(self, url: str) -> str:
        """The last part of the address's path, percent-decoded; empty when there is none."""
        try:
            path = urlsplit(url.strip()).path
        except ValueError:
            return ""
        return unquote(path.rsplit("/", 1)[-1])

    def _extension_for(self, content_type: str) -> str:
        """The extension that fits a content type, when it is a safe one, or ``bin``."""
        media_type = content_type.split(";", 1)[0].strip().lower()
        extension = CONTENT_TYPE_EXTENSIONS.get(media_type, DEFAULT_EXTENSION)
        return extension if extension in SAFE_EXTENSIONS else DEFAULT_EXTENSION

    def _candidate(self, stem: str, extension: str, number: int) -> str:
        """Build the name with a number (from 2 on), cut to ``FILE_NAME_MAX_CHARS``.

        The stem is cut first, so the number and the extension always survive.
        """
        ending = f"{EXTENSION_MARK}{extension}" if number == 1 else f"-{number}.{extension}"
        room = FILE_NAME_MAX_CHARS - len(ending) - len(DEVICE_MARK)
        cut = stem[:room].strip(NAME_EDGES) or DEFAULT_STEM
        device = cut.split(EXTENSION_MARK, 1)[0]
        if device.upper() in RESERVED_FILE_NAMES:
            cut = f"{DEVICE_MARK}{cut}"
        return f"{cut}{ending}"
