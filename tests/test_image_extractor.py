import time
from typing import Final

import pytest
from scrapelab.core.errors import DataLimitError
from scrapelab.core.extractors.image_extractor import ImageExtractor
from scrapelab.core.models import PAGE_URL_COLUMN, DatasetKind

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()
# A bound that tells seconds from minutes: a busy machine runs these several times slower.
QUICK_SECONDS: Final[float] = 12.0


class TestImageExtractor:
    """Behaviour of ImageExtractor on the home page and on edge cases."""

    def test_home_page_images_are_absolute(self) -> None:
        """Every image is listed with an absolute ``src``; a missing ``alt`` is empty."""
        page = PAGES.page("index.html")
        (images,) = ImageExtractor().extract(page)
        assert images.name == "Images"
        assert images.kind is DatasetKind.IMAGES
        assert images.columns == (PAGE_URL_COLUMN, "src", "alt", "heading")
        assert images.rows == (
            (page.url, PAGES.url("images/logo.svg"), "Sample Shop logo", "Sample Shop"),
            (page.url, PAGES.url("images/lamp.svg"), "Brass desk lamp", ""),
            (page.url, PAGES.url("images/banner.svg"), "", ""),
        )

    def test_listing_images_resolve_against_the_page_folder(self) -> None:
        """``../images/item.svg`` on a listing page points to the site's image folder."""
        (images,) = ImageExtractor().extract(PAGES.page("listing/page-1.html"))
        assert {row[1] for row in images.rows} == {PAGES.url("images/item.svg")}
        assert images.rows[0][2] == "Oak side table"

    def test_card_images_get_the_heading_of_their_card(self) -> None:
        """Each picture of a listing is paired with the heading of its own card."""
        (images,) = ImageExtractor().extract(PAGES.page("listing/page-1.html"))
        assert [row[3] for row in images.rows[:2]] == ["Oak Side Table", "Linen Cushion"]

    def test_heading_is_found_when_the_picture_has_no_src_yet(self) -> None:
        """A shop card whose picture a script fills in later gives its name and its picture."""
        card = (
            "<article><div class='body'><h2><a href='/p/{n}.html'> Product\n {n} </a></h2></div>"
            "<div class='thumb'><a href='/p/{n}.html'><picture>"
            "<source srcset='/img/{n}.webp 320w'><img srcset='/img/{n}.jpg 320w'>"
            "</picture></a></div></article>"
        )
        html = "<h1>Shop</h1><section>" + "".join(card.format(n=n) for n in (1, 2, 3, 4)) + "</section>"
        (images,) = ImageExtractor().extract(PAGES.inline(html))
        assert [(row[1], row[3]) for row in images.rows] == [
            (PAGES.url(f"img/{n}.jpg"), f"Product {n}") for n in (1, 2, 3, 4)
        ]

    def test_image_outside_any_item_has_no_heading(self) -> None:
        """A block with more headings than one item has is a list, so no heading is given."""
        html = (
            "<main><img src='/banner.png'><h2>One</h2><h2>Two</h2><h2>Three</h2><h2>Four</h2></main>"
            "<footer><div><div><div><div><div><div><div><img src='/deep.png'></div></div></div>"
            "</div></div></div></div></footer>"
        )
        (images,) = ImageExtractor().extract(PAGES.inline(html))
        assert [row[3] for row in images.rows] == ["", ""]

    def test_heading_text_is_read_in_order(self) -> None:
        """Nested parts and the text after them come out in reading order; comments do not."""
        html = (
            "<div><h2><a><b>Oak</b> side</a> table <!-- note --> <i>new</i>!</h2>"
            "<img src='/t.png'></div>"
        )
        (images,) = ImageExtractor().extract(PAGES.inline(html))
        assert images.rows[0][3] == "Oak side table new !"

    def test_image_inside_a_heading_gets_its_text(self) -> None:
        """A picture placed in the heading itself is paired with that heading."""
        html = "<div><h3><img src='/icon.png'> News of the day</h3></div>"
        (images,) = ImageExtractor().extract(PAGES.inline(html))
        assert images.rows[0][3] == "News of the day"

    def test_inline_and_missing_sources_are_skipped(self) -> None:
        """``data:`` images, images without any address and blank ``src`` are left out."""
        html = "<img src='data:image/png;base64,AAAA'><img alt='nothing'><img src=' '>"
        assert ImageExtractor().extract(PAGES.inline(html)) == ()

    @pytest.mark.parametrize(
        ("html", "expected"),
        [
            pytest.param("<img data-src='lazy.png'>", "lazy.png", id="data-src-alone"),
            pytest.param(
                "<img src='data:image/gif;base64,AAAA' data-src='/real.jpg'>",
                "real.jpg",
                id="data-src-behind-inline-placeholder",
            ),
            pytest.param(
                "<img src='/spacer.gif' data-lazy-src='/real.jpg'>",
                "real.jpg",
                id="lazy-address-before-placeholder-file",
            ),
            pytest.param("<img data-original='a/b.webp'>", "a/b.webp", id="data-original"),
            pytest.param(
                "<img srcset='small.jpg 480w, large.jpg 1080w'>", "small.jpg", id="srcset"
            ),
            pytest.param("<img srcset='one.png, two.png 2x'>", "one.png", id="srcset-bare"),
            pytest.param("<img data-srcset='set.jpg 1x'>", "set.jpg", id="data-srcset"),
            pytest.param(
                "<picture><source srcset='wide.avif 2x'><img alt='x'></picture>",
                "wide.avif",
                id="picture-source",
            ),
            pytest.param(
                "<div style='height:9px; background-image: url(\"bg/hero.jpg\")'></div>",
                "bg/hero.jpg",
                id="background-image",
            ),
            pytest.param(
                "<a style='BACKGROUND:#fff url( tile.png ) no-repeat'>x</a>",
                "tile.png",
                id="background-shorthand",
            ),
            pytest.param(
                "<picture><source data-srcset='late.webp'>"
                "<img src='data:image/gif;base64,AAAA'></picture>",
                "late.webp",
                id="picture-lazy-source",
            ),
        ],
    )
    def test_images_filled_in_by_scripts_are_listed(self, html: str, expected: str) -> None:
        """The address a script would put in ``src`` later is read where the page keeps it."""
        (images,) = ImageExtractor().extract(PAGES.inline(html))
        assert [row[1] for row in images.rows] == [PAGES.url(expected)]

    def test_other_addresses_in_a_style_are_not_pictures(self) -> None:
        """A cursor, a list marker and an inline ``data:`` background give nothing."""
        html = (
            "<p style='cursor: url(hand.cur), auto'>a</p>"
            "<ul style='list-style-image: url(dot.png)'><li>b</li></ul>"
            "<div style='background: url(data:image/png;base64,AAAA)'></div>"
        )
        assert ImageExtractor().extract(PAGES.inline(html)) == ()

    def test_source_outside_a_picture_is_not_an_image_address(self) -> None:
        """A ``<source>`` of a video next to an image without address gives nothing."""
        html = "<video><source srcset='clip.mp4'><img alt='x'></video>"
        assert ImageExtractor().extract(PAGES.inline(html)) == ()

    def test_page_without_images_gives_nothing(self) -> None:
        """The empty page gives an empty tuple."""
        assert ImageExtractor().extract(PAGES.page("empty.html")) == ()


class TestImageExtractorWorkIsBounded:
    """Hostile pages finish quickly, with a result or ``DataLimitError``."""

    @pytest.mark.parametrize(
        "html",
        [
            pytest.param("<img src=data:x>" * 150_000, id="150000-inline-images"),
            pytest.param("<span>" * 200_000 + "<img src=/x>" * 20_000, id="deep-images"),
            pytest.param(
                "<i style='background:url(/x)'>" * 40_000, id="40000-nested-backgrounds"
            ),
            pytest.param(
                "<div>" * 3_000 + "<h2>t</h2><img src=/x>" * 40_000, id="40000-headed-images"
            ),
            pytest.param("<h2>" * 30_000 + "<img src=/x>" * 30_000, id="30000-nested-headings"),
            pytest.param(
                "<h2>" + "<b>t</b>" * 400_000 + "</h2><img src=/x>", id="400000-part-heading"
            ),
            pytest.param(
                "<i style='background:" + "url( " * 600_000 + "'>", id="3000000-character-style"
            ),
            pytest.param(
                "<img src='/" + "x" * 2_400_000 + "' alt='" + "y " * 1_200_000 + "'>",
                id="4800000-character-attributes",
            ),
        ],
    )
    def test_hostile_page_is_read_quickly(self, html: str) -> None:
        """Numerous, deep and huge images are read in time."""
        began = time.perf_counter()
        ImageExtractor().extract(PAGES.inline(html))
        assert time.perf_counter() - began < QUICK_SECONDS

    def test_too_many_images_are_refused_quickly(self) -> None:
        """A 2.4 MB page of 200 000 images ends in ``DataLimitError`` in time."""
        began = time.perf_counter()
        with pytest.raises(DataLimitError):
            ImageExtractor().extract(PAGES.inline("<img src=/x>" * 200_000))
        assert time.perf_counter() - began < QUICK_SECONDS
