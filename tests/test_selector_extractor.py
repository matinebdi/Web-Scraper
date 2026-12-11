import logging
import time
from typing import Final

import pytest
from scrapelab.core.errors import DataLimitError, ExtractionError
from scrapelab.core.extractors.selector_extractor import SelectorExtractor
from scrapelab.core.limits import (
    MAX_FIELDS,
    MAX_ITEM_DEPTH,
    MAX_NESTED_ITEM_NODES,
    MAX_RECORD_TEXT_CHARS,
    MAX_ROWS_PER_DATASET,
)
from scrapelab.core.models import PAGE_URL_COLUMN, DatasetKind, FieldSpec

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()
CARD_FIELDS: Final[tuple[FieldSpec, ...]] = (
    FieldSpec("title", "h2.title", ""),
    FieldSpec("price", "span.price", ""),
    FieldSpec("link", "a.more", "href"),
    FieldSpec("image", "img", "src"),
    FieldSpec("alt", "img", "alt"),
)
EXTRACTOR_LOGGER: Final[str] = "scrapelab.core.extractors.selector_extractor"
QUICK_SECONDS: Final[float] = 5.0
NO_MATCH_FIELDS: Final[tuple[FieldSpec, ...]] = tuple(
    FieldSpec(f"b{index}", "b", "") for index in range(MAX_FIELDS)
)


class TestSelectorExtractor:
    """Behaviour of SelectorExtractor on the listing pages and on bad selectors."""

    def test_listing_cards_become_records(self) -> None:
        """Each card is a record; text is read, ``href`` and ``src`` are made absolute."""
        page = PAGES.page("listing/page-1.html")
        (records,) = SelectorExtractor("article.card", CARD_FIELDS).extract(page)
        assert records.name == "Records"
        assert records.kind is DatasetKind.RECORDS
        assert records.columns == (PAGE_URL_COLUMN, "title", "price", "link", "image", "alt")
        assert len(records.rows) == 4
        assert records.rows[0] == (
            page.url,
            "Oak Side Table",
            "€89.00",
            PAGES.url("listing/item-01.html"),
            PAGES.url("images/item.svg"),
            "Oak side table",
        )

    def test_missing_field_or_attribute_is_an_empty_cell(self) -> None:
        """A field that matches nothing, or lacks its attribute, gives an empty cell."""
        html = "<div class='i'><b>x</b></div><div class='i'><i>y</i><b>z</b></div>"
        fields = (
            FieldSpec("bold", "b", ""),
            FieldSpec("italic", "i", ""),
            FieldSpec("id", "b", "id"),
        )
        (records,) = SelectorExtractor("div.i", fields).extract(PAGES.inline(html))
        assert [row[1:] for row in records.rows] == [("x", "", ""), ("z", "y", "")]

    def test_only_the_first_match_counts(self) -> None:
        """A field selector matching several elements reads the first one."""
        html = "<ul><li> one </li><li>two</li></ul>"
        extractor = SelectorExtractor("ul", (FieldSpec("item", "li", ""),))
        (records,) = extractor.extract(PAGES.inline(html))
        assert records.rows[0][1] == "one"

    def test_parsel_pseudo_elements_are_accepted(self) -> None:
        """``::text`` and ``::attr()`` select a node whose value is the cell."""
        html = "<p class='i'>Hello <b>you</b><a href='x.html'>go</a></p>"
        fields = (
            FieldSpec("own_text", "p::text", ""),
            FieldSpec("href", "a::attr(href)", ""),
            FieldSpec("attr_of_text", "p::text", "href"),
        )
        (records,) = SelectorExtractor("p.i", fields).extract(PAGES.inline(html))
        assert records.rows[0][1:] == ("Hello", "x.html", "")

    def test_no_matching_item_gives_nothing(self) -> None:
        """The JavaScript page has no cards in its HTML, so there is no dataset."""
        extractor = SelectorExtractor("article.card", CARD_FIELDS)
        assert extractor.extract(PAGES.page("js/index.html")) == ()

    def test_records_without_fields_list_only_the_page(self) -> None:
        """With no fields, each item is a row holding only the page address."""
        page = PAGES.page("listing/page-2.html")
        (records,) = SelectorExtractor("article.card", ()).extract(page)
        assert records.rows == ((page.url,),) * 4

    @pytest.mark.parametrize("selector", ["article[", "", "  ", "p:nth-child(x)", "a::foo"])
    def test_invalid_item_selector_is_refused_at_construction(self, selector: str) -> None:
        """A selector that is not valid CSS fails before any page is read."""
        with pytest.raises(ExtractionError, match="item selector"):
            SelectorExtractor(selector, CARD_FIELDS)

    def test_invalid_field_selector_is_refused_at_construction(self) -> None:
        """A field selector that is not valid CSS names the field in the error."""
        fields = (FieldSpec("title", "h2.title", ""), FieldSpec("price", "span[", ""))
        with pytest.raises(ExtractionError, match="'price'"):
            SelectorExtractor("article.card", fields)

    def test_field_named_page_url_is_refused(self) -> None:
        """The ``page_url`` column always holds the page address, so no field may take it."""
        with pytest.raises(ExtractionError, match="page_url"):
            SelectorExtractor("article.card", (FieldSpec("page_url", "a", "href"),))

    def test_repeated_field_names_are_refused(self) -> None:
        """Two fields with one name could not be two columns."""
        fields = (FieldSpec("x", "a", ""), FieldSpec("x", "b", ""))
        with pytest.raises(ValueError, match="unique"):
            SelectorExtractor("div", fields)

    def test_too_many_fields_are_refused(self) -> None:
        """More than ``MAX_FIELDS`` fields are refused."""
        fields = tuple(FieldSpec(f"f{index}", "b", "") for index in range(MAX_FIELDS + 1))
        with pytest.raises(ValueError, match=str(MAX_FIELDS)):
            SelectorExtractor("div", fields)

    def test_first_match_is_taken_for_every_kind_of_selector(self) -> None:
        """One step, a combinator, a group and ``::text`` all give their first match."""
        html = "<div class='i'><p>a<b>b</b></p><section><p class='x'>c</p></section></div>"
        fields = (
            FieldSpec("step", "p", ""),
            FieldSpec("combined", "section p", ""),
            FieldSpec("group", "b, .x", ""),
            FieldSpec("text", "p::text", ""),
        )
        (records,) = SelectorExtractor("div.i", fields).extract(PAGES.inline(html))
        assert records.rows[0][1:] == ("ab", "c", "b", "a")

    def test_nested_items_are_read_up_to_the_depth_limit(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Items nested more than ``MAX_ITEM_DEPTH`` deep give no record and one warning."""
        depth = MAX_ITEM_DEPTH + 3
        html = "".join(f"<div class='c'><b>{level}</b>" for level in range(depth))
        extractor = SelectorExtractor("div.c", (FieldSpec("level", "b", ""),))
        with caplog.at_level(logging.WARNING, logger=EXTRACTOR_LOGGER):
            (records,) = extractor.extract(PAGES.inline(html))
        assert [row[1] for row in records.rows] == [str(level) for level in range(MAX_ITEM_DEPTH)]
        assert [record.levelno for record in caplog.records] == [logging.WARNING]
        assert "skipped 3 items" in caplog.records[0].getMessage()

    def test_scope_reads_the_item_itself(self) -> None:
        """``:scope`` gives the item's whole text, or an attribute of the item element."""
        html = (
            "<a class='i' href='one.html'> Oak <b>table</b> </a>"
            "<a class='i' href='two.html'>Pine</a>"
        )
        fields = (FieldSpec("text", ":scope", ""), FieldSpec("link", " :scope ", "href"))
        page = PAGES.inline(html)
        (records,) = SelectorExtractor("a.i", fields).extract(page)
        assert [row[1:] for row in records.rows] == [
            ("Oak table", PAGES.url("one.html")),
            ("Pine", PAGES.url("two.html")),
        ]

    @pytest.mark.parametrize(
        ("image", "expected"),
        [
            ("<img src='a.png'>", "a.png"),
            ("<img data-src='lazy.png' src='data:image/gif;base64,R0lGOD'>", "lazy.png"),
            ("<img srcset='small.png 1x, big.png 2x'>", "small.png"),
            ("<picture><source srcset='p.webp 1x'><img alt='x'></picture>", "p.webp"),
        ],
        ids=["src", "lazy", "srcset", "picture"],
    )
    def test_src_of_an_image_finds_a_script_filled_address(
        self, image: str, expected: str
    ) -> None:
        """A field reading ``src`` from an ``<img>`` finds its address as ImageExtractor does."""
        extractor = SelectorExtractor("div.i", (FieldSpec("image", "img", "src"),))
        (records,) = extractor.extract(PAGES.inline(f"<div class='i'>{image}</div>"))
        assert records.rows[0][1] == PAGES.url(expected)

    def test_src_of_an_image_without_a_web_address_is_read_as_written(self) -> None:
        """An image with only an inline picture keeps its ``src`` as the page wrote it."""
        html = "<div class='i'><img src='data:image/gif;base64,R0lGOD'></div>"
        extractor = SelectorExtractor("div.i", (FieldSpec("image", "img", "src"),))
        (records,) = extractor.extract(PAGES.inline(html))
        assert records.rows[0][1] == "data:image/gif;base64,R0lGOD"

    def test_src_of_another_element_is_read_as_an_attribute(self) -> None:
        """Only an ``<img>`` is looked at by ImageAddress; a ``<script src>`` is not."""
        html = "<div class='i'><script src='s.js' data-src='no.js'></script></div>"
        extractor = SelectorExtractor("div.i", (FieldSpec("script", "script", "src"),))
        (records,) = extractor.extract(PAGES.inline(html))
        assert records.rows[0][1] == PAGES.url("s.js")

    def test_more_items_than_rows_are_refused_before_reading(self) -> None:
        """One item more than ``MAX_ROWS_PER_DATASET`` is refused with ``DataLimitError``."""
        html = "<li>x</li>" * (MAX_ROWS_PER_DATASET + 1)
        extractor = SelectorExtractor("li", (FieldSpec("text", "li", ""),))
        with pytest.raises(DataLimitError, match=str(MAX_ROWS_PER_DATASET)):
            extractor.extract(PAGES.inline(html))


class TestSelectorExtractorWorkIsBounded:
    """Hostile pages finish quickly, with a result or ``DataLimitError``.

    The bound ``QUICK_SECONDS`` is generous on purpose; the times measured on the
    development machine are a small fraction of it.
    """

    def test_nested_items_reviewers_page_is_read_quickly(self) -> None:
        """76 KB of nested ``<div><span>`` (263 s before) gives the readable records in time."""
        html = "<div><span>" * 7_000
        began = time.perf_counter()
        (records,) = SelectorExtractor("div", (FieldSpec("s", "span", ""),)).extract(
            PAGES.inline(html)
        )
        assert time.perf_counter() - began < QUICK_SECONDS
        assert len(records.rows) == MAX_ITEM_DEPTH

    @pytest.mark.parametrize(
        ("html", "item", "fields", "message"),
        [
            pytest.param(
                "<div><span>x" * 200_000,
                "div",
                (FieldSpec("s", "span", ""),),
                str(MAX_ROWS_PER_DATASET),
                id="200000-nested-items",
            ),
            pytest.param(
                "<div>" * MAX_ITEM_DEPTH + "<i></i>" * 690_000,
                "div",
                NO_MATCH_FIELDS,
                str(MAX_NESTED_ITEM_NODES),
                id="nested-items-around-690000-elements",
            ),
            pytest.param(
                "<div>" * MAX_ITEM_DEPTH + "<a href='" + "x" * 4_800_000 + "'>y</a>",
                "div",
                tuple(FieldSpec(f"a{index}", "a", "href") for index in range(MAX_FIELDS)),
                str(MAX_RECORD_TEXT_CHARS),
                id="4800000-character-attribute",
            ),
        ],
    )
    def test_hostile_page_is_refused_quickly(
        self, html: str, item: str, fields: tuple[FieldSpec, ...], message: str
    ) -> None:
        """Too many items, too much nested searching or reading end in ``DataLimitError``."""
        extractor = SelectorExtractor(item, fields)
        began = time.perf_counter()
        with pytest.raises(DataLimitError, match=message):
            extractor.extract(PAGES.inline(html))
        assert time.perf_counter() - began < QUICK_SECONDS

    def test_items_deep_inside_nested_elements_are_read_quickly(self) -> None:
        """20 000 items under 200 000 nested elements are read, and let go of, in time."""
        html = "<span>" * 200_000 + "<li><b>x</b></li>" * 20_000
        began = time.perf_counter()
        (records,) = SelectorExtractor("li", (FieldSpec("b", "b", ""),)).extract(
            PAGES.inline(html)
        )
        assert time.perf_counter() - began < QUICK_SECONDS
        assert len(records.rows) == 20_000
