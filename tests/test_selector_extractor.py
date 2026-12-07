from typing import Final

import pytest
from scrapelab.core.errors import ExtractionError
from scrapelab.core.extractors.selector_extractor import SelectorExtractor
from scrapelab.core.limits import MAX_FIELDS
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
