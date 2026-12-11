from typing import Any, Final

import pytest
from parsel import Selector
from scrapelab.core.extractors.image_address import ImageAddress
from scrapelab.core.limits import MAX_PICTURE_SOURCES

PAGE_URL: Final[str] = "https://shop.example/catalog/page.html"


class TestImageAddress:
    """Where ImageAddress finds the address of an ``<img>``, and when it finds none."""

    def _image(self, markup: str) -> Any:
        """Parse a fragment and return its first ``<img>`` element.

        Args:
            markup: HTML holding at least one ``<img>``.

        Returns:
            The lxml element of the first image.
        """
        images = Selector(text=f"<html><body>{markup}</body></html>", type="html").xpath("//img")
        assert images, "the fragment holds no image"
        return images[0].root

    @pytest.mark.parametrize(
        ("markup", "expected"),
        [
            ("<img src='a.png'>", "https://shop.example/catalog/a.png"),
            ("<img src='/a.png' data-src='lazy.png'>", "https://shop.example/catalog/lazy.png"),
            ("<img data-lazy-src='//cdn.example/x.jpg'>", "https://cdn.example/x.jpg"),
            ("<img srcset='s.png 1x, b.png 2x'>", "https://shop.example/catalog/s.png"),
            ("<img data-srcset='s.png, b.png 2x'>", "https://shop.example/catalog/s.png"),
            (
                "<picture><source srcset='p.webp'><source srcset='q.jpg'><img></picture>",
                "https://shop.example/catalog/p.webp",
            ),
        ],
        ids=["src", "lazy-first", "protocol-relative", "srcset", "data-srcset", "picture"],
    )
    def test_address_is_found_in_order(self, markup: str, expected: str) -> None:
        """Lazy attributes come first, then ``src``, ``srcset`` and the picture's source."""
        assert ImageAddress().of(PAGE_URL, self._image(markup)) == expected

    @pytest.mark.parametrize(
        "markup",
        [
            "<img>",
            "<img src=''>",
            "<img src='#top'>",
            "<img src='data:image/gif;base64,R0lGOD'>",
            "<img src='javascript:alert(1)'>",
            "<img src='http://[bad'>",
            "<video><source srcset='v.mp4'><img></video>",
        ],
        ids=["none", "empty", "fragment", "data", "javascript", "malformed", "video-source"],
    )
    def test_image_without_a_web_address_gives_none(self, markup: str) -> None:
        """Inline, empty, non-web and malformed addresses, and video sources, are not kept."""
        assert ImageAddress().of(PAGE_URL, self._image(markup)) is None

    def test_element_that_is_not_an_image_gives_none(self) -> None:
        """Only an ``<img>`` has an address here; a ``<div>`` with ``src`` has none."""
        (division,) = Selector(text="<div src='a.png'></div>", type="html").xpath("//div")
        assert ImageAddress().of(PAGE_URL, division.root) is None

    def test_picture_walk_is_bounded(self) -> None:
        """A picture with more sources than ``MAX_PICTURE_SOURCES`` is given up on."""
        sources = "<source srcset='p.webp'>" + "<span></span>" * MAX_PICTURE_SOURCES
        markup = f"<picture>{sources}<img></picture>"
        assert ImageAddress().of(PAGE_URL, self._image(markup)) is None
