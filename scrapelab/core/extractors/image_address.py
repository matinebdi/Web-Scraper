from typing import Any, Final
from urllib.parse import urljoin, urlsplit

from scrapelab.core.limits import MAX_PICTURE_SOURCES

IMAGE_TAG: Final[str] = "img"
LAZY_ATTRIBUTES: Final[tuple[str, ...]] = (
    "data-src",
    "data-lazy-src",
    "data-original",
    "data-lazy",
)
SET_ATTRIBUTES: Final[tuple[str, ...]] = ("srcset", "data-srcset", "data-lazy-srcset")
PICTURE_TAG: Final[str] = "picture"
SOURCE_TAG: Final[str] = "source"
ADDRESS_SCHEMES: Final[frozenset[str]] = frozenset({"http", "https"})


class ImageAddress:
    """Finds the web address of one ``<img>`` element.

    Pages that load their pictures with JavaScript keep the real address somewhere else
    than ``src`` until the picture is needed, so the address is looked for in this order:
    the usual lazy-loading attributes (``LAZY_ATTRIBUTES``), ``src``, the first address of
    the image's own ``srcset`` (``SET_ATTRIBUTES``), then the first address of a
    ``<source>`` placed before the image in its ``<picture>``. Only http and https
    addresses count; an inline ``data:`` image with no other address has none.
    """

    def of(self, page_url: str, image: Any) -> str | None:
        """The web address of one image.

        Args:
            page_url: Address of the page, to join relative addresses to.
            image: The lxml element of an ``<img>``.

        Returns:
            The absolute http or https address, or None when the image has none or the
            element is not an ``<img>``.
        """
        if image.tag != IMAGE_TAG:
            return None
        for name in LAZY_ATTRIBUTES:
            address = self._web_address(page_url, image.get(name, ""))
            if address is not None:
                return address
        address = self._web_address(page_url, image.get("src", ""))
        if address is not None:
            return address
        address = self._set_address(page_url, image)
        if address is not None:
            return address
        return self._picture_address(page_url, image)

    def _set_address(self, page_url: str, element: Any) -> str | None:
        """First web address in the ``srcset`` of an ``<img>`` or ``<source>``, or None.

        A ``srcset`` lists addresses, each followed by a width or density and a comma; an
        address holds no blank, so the first word, without a closing comma, is the first
        address.
        """
        for name in SET_ATTRIBUTES:
            words = element.get(name, "").split(None, 1)
            if words:
                address = self._web_address(page_url, words[0].rstrip(","))
                if address is not None:
                    return address
        return None

    def _picture_address(self, page_url: str, image: Any) -> str | None:
        """Web address offered by the first ``<source>`` of the image's ``<picture>``, or None.

        The page is read with a parser that does not know ``<source>`` closes itself, so
        the sources of a picture arrive nested, the image inside the last one; a parser
        that knows gives them as elements before the image. Both shapes are walked the
        same way: from the image to the element before it, or to its parent when there is
        none, for at most ``MAX_PICTURE_SOURCES`` steps. The walk succeeds on reaching the
        ``<picture>`` as a parent and gives up on any other parent than a ``<source>``, so
        the sources of a ``<video>`` or ``<audio>`` are never taken for pictures.
        """
        found: str | None = None
        element = image
        for _ in range(MAX_PICTURE_SOURCES):
            previous = element.getprevious()
            if previous is None:
                element = element.getparent()
                if element is None or element.tag not in (PICTURE_TAG, SOURCE_TAG):
                    return None
                if element.tag == PICTURE_TAG:
                    return found
            else:
                element = previous
            if element.tag == SOURCE_TAG:
                found = self._set_address(page_url, element) or found
        return None

    def _web_address(self, page_url: str, link: str) -> str | None:
        """Absolute http or https address of a link, or None when the link is not one.

        Empty links and bare fragments point back at the page itself, and other schemes
        (``data:``, ``javascript:``) are not pictures on the web, so all give None.
        """
        trimmed = link.strip()
        if not trimmed or trimmed.startswith("#"):
            return None
        try:
            joined = urljoin(page_url, trimmed)
            parts = urlsplit(joined)
        except ValueError:
            # A link Python cannot parse is not a usable address.
            return None
        if parts.scheme.lower() not in ADDRESS_SCHEMES or not parts.netloc:
            return None
        return joined
