import re
from itertools import islice
from typing import Any, Final

from scrapelab.core.extractors.extractor import Extractor
from scrapelab.core.limits import (
    MAX_BLOCK_HEADINGS,
    MAX_HEADING_REACH,
    MAX_IMAGE_HEADING_CHARS,
    MAX_IMAGE_HEADING_STEPS,
    MAX_IMAGE_HEADINGS,
    MAX_PICTURE_SOURCES,
)
from scrapelab.core.models import Dataset, DatasetKind, FetchedPage

IMAGES_DATASET_NAME: Final[str] = "Images"
IMAGE_COLUMNS: Final[tuple[str, ...]] = ("src", "alt", "heading")
HEADING_XPATH: Final[str] = "//h1 | //h2 | //h3 | //h4 | //h5 | //h6"
IMAGE_XPATH: Final[str] = "//img | //*[contains(@style, 'url(')]"
IMAGE_TAG: Final[str] = "img"
BACKGROUND_WORD: Final[str] = "background"
BACKGROUND_ADDRESS: Final[re.Pattern[str]] = re.compile(r"url\(\s*['\"]?([^'\")\s]+)")
LAZY_ATTRIBUTES: Final[tuple[str, ...]] = (
    "data-src",
    "data-lazy-src",
    "data-original",
    "data-lazy",
)
SET_ATTRIBUTES: Final[tuple[str, ...]] = ("srcset", "data-srcset", "data-lazy-srcset")
PICTURE_TAG: Final[str] = "picture"
SOURCE_TAG: Final[str] = "source"


class ImageExtractor(Extractor):
    """Lists the address and description of every image on a page.

    An image is listed when one of its addresses is an http or https address. Pages that
    load their pictures with JavaScript keep the real address somewhere else than ``src``
    until the picture is needed, so the address is looked for in this order: the usual
    lazy-loading attributes (``LAZY_ATTRIBUTES``), ``src``, the first address of the
    image's own ``srcset`` (``SET_ATTRIBUTES``), then the first address of a ``<source>``
    placed before the image in its ``<picture>``. An element of another kind is listed
    too when its own ``style`` draws a picture as its background (``background`` or
    ``background-image`` with ``url(...)``), with an empty ``alt``. Inline ``data:``
    images with no other address, and backgrounds set in a style sheet, are left out. A
    missing ``alt`` is an empty cell.

    Each image also gets the heading of the block it stands in (``heading``), so a
    product card or an article teaser gives its name next to its picture, whether or not
    the picture has an ``alt``. The block is the nearest element around the image, at
    most ``MAX_HEADING_REACH`` levels up, that holds a heading (``h1`` to ``h6``) at most
    as many levels down; its first heading is taken. A block holding more than
    ``MAX_BLOCK_HEADINGS`` headings is a list or a whole page and not one item, so the
    cell stays empty then. Only the first ``MAX_IMAGE_HEADINGS`` headings of a page take
    part, each read up to ``MAX_IMAGE_HEADING_CHARS`` characters and through at most
    ``MAX_IMAGE_HEADING_STEPS`` steps inside it, so headings nested by the thousand cost
    no more than as many apart.

    The images are read as lxml elements, without building a parsel ``Selector`` for
    each, and let go of deepest first (see ``Extractor._hold``), so a page of a million
    images, or of many images deep inside nested elements, is read in time.
    """

    def extract(self, page: FetchedPage) -> tuple[Dataset, ...]:
        """List the images of one page in document order.

        Args:
            page: The downloaded page; relative addresses are joined to its ``url``.

        Returns:
            One dataset named ``Images`` with columns ``page_url``, ``src``, ``alt`` and
            ``heading``,
            or no dataset when the page has no image with a web address.

        Raises:
            ExtractionError: If the page cannot be parsed.
            DataLimitError: If the page has more than ``MAX_ROWS_PER_DATASET`` images.
        """
        root = self._parse(page).root
        images: list[Any] = root.xpath(IMAGE_XPATH)
        nodes: list[Any] = images + root.xpath(HEADING_XPATH)[:MAX_IMAGE_HEADINGS]
        held = self._hold(nodes, page.url)
        rows: list[tuple[str, ...]] = []
        blocks: dict[Any, tuple[str, int]] = {}
        try:
            self._note_blocks(nodes[len(images) :], blocks)
            for image in images:
                src = self._address(page.url, image)
                if src is not None:
                    alt = " ".join(image.get("alt", "").split())
                    heading = self._heading_of(image, blocks)
                    self._add_row(rows, (src, alt, heading), IMAGES_DATASET_NAME)
        finally:
            images.clear()
            blocks.clear()
            self._release(nodes, held)
        if not rows:
            return ()
        dataset = self._dataset(page, IMAGES_DATASET_NAME, DatasetKind.IMAGES, IMAGE_COLUMNS, rows)
        return (dataset,)

    def _note_blocks(self, headings: list[Any], blocks: dict[Any, tuple[str, int]]) -> None:
        """Note, for every element around a heading, its first heading and how many it holds.

        Args:
            headings: The page's headings in document order.
            blocks: Filled in here: each heading and each of its ancestors up to
                ``MAX_HEADING_REACH`` levels, mapped to the text of the first heading
                counted there and the number counted.
        """
        for heading in headings:
            text = self._heading_text(heading)
            element = heading
            for _ in range(MAX_HEADING_REACH + 1):
                if element is None:
                    break
                first, count = blocks.get(element, (text, 0))
                blocks[element] = (first, count + 1)
                element = element.getparent()

    def _heading_text(self, heading: Any) -> str:
        """Text of a heading in reading order, with single spaces, cut to the limits.

        The elements inside the heading are walked with a list of what is still to do
        instead of ``itertext``, which would read the whole of a heading that holds
        thousands of others. A step is the start of an element (its own text) or its end
        (the text after it); the walk stops after ``MAX_IMAGE_HEADING_STEPS`` steps.
        """
        parts: list[str] = []
        todo: list[tuple[Any, bool]] = [(heading, False)]
        for _ in range(MAX_IMAGE_HEADING_STEPS):
            if not todo:
                break
            node, ended = todo.pop()
            if ended:
                parts.append(node.tail or "")
                continue
            if isinstance(node.tag, str):
                parts.append(node.text or "")
            if node is not heading:
                todo.append((node, True))
            children = list(islice(node.iterchildren(), MAX_IMAGE_HEADING_STEPS))
            todo.extend((child, False) for child in reversed(children))
        return " ".join(" ".join(parts).split())[:MAX_IMAGE_HEADING_CHARS]

    def _heading_of(self, image: Any, blocks: dict[Any, tuple[str, int]]) -> str:
        """Heading of the block an image stands in, or an empty string.

        Args:
            image: The image element.
            blocks: What ``_note_blocks`` noted for the page.
        """
        element = image
        for _ in range(MAX_HEADING_REACH + 1):
            if element is None:
                return ""
            found = blocks.get(element)
            if found is not None:
                return found[0] if found[1] <= MAX_BLOCK_HEADINGS else ""
            element = element.getparent()
        return ""

    def _address(self, page_url: str, image: Any) -> str | None:
        """Web address of one image, or None when it has none.

        Args:
            page_url: Address of the page, to join relative addresses to.
            image: The ``<img>`` element, or an element whose ``style`` holds ``url(``.
        """
        if image.tag != IMAGE_TAG:
            return self._background_address(page_url, image)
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

    def _background_address(self, page_url: str, element: Any) -> str | None:
        """Web address of the picture an element's own ``style`` draws behind it, or None."""
        style = element.get("style", "")
        if BACKGROUND_WORD not in style.lower():
            return None
        found = BACKGROUND_ADDRESS.search(style)
        if found is None:
            return None
        return self._web_address(page_url, found.group(1))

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
