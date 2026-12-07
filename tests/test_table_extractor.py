from typing import Final

import pytest
from scrapelab.core.errors import DataLimitError
from scrapelab.core.extractors.table_extractor import TableExtractor
from scrapelab.core.limits import MAX_COLUMNS_PER_DATASET, MAX_DATASETS
from scrapelab.core.models import PAGE_URL_COLUMN, DatasetKind

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()


class TestTableExtractor:
    """Behaviour of TableExtractor on the test site's tables and on edge cases."""

    def test_table_with_caption_and_head(self) -> None:
        """The ``#rates`` table is named by its caption and its header comes from ``thead``."""
        page = PAGES.page("tables.html")
        rates = TableExtractor().extract(page)[0]
        assert rates.name == "Shipping rates"
        assert rates.kind is DatasetKind.TABLE
        assert rates.columns == (PAGE_URL_COLUMN, "Zone", "Days", "Price")
        assert rates.rows == (
            (page.url, "Domestic", "2", "€4.90"),
            (page.url, "Europe", "5", "€9.90"),
            (page.url, "World", "12", "€19.90"),
        )

    def test_table_without_header_is_named_by_id_and_padded(self) -> None:
        """``#raw`` has generated column names and its short middle row is padded."""
        page = PAGES.page("tables.html")
        raw = TableExtractor().extract(page)[1]
        assert raw.name == "raw"
        assert raw.columns == (PAGE_URL_COLUMN, "Column 1", "Column 2", "Column 3")
        assert [row[1:] for row in raw.rows] == [
            ("alpha", "1", "red"),
            ("beta", "2", ""),
            ("gamma", "3", "blue"),
        ]

    def test_unnamed_and_repeated_names_are_made_unique(self) -> None:
        """Tables are named ``Table N`` without caption or id, and repeated names get a number."""
        row = "<tr><td>x</td></tr>"
        html = (
            f"<table>{row}</table><table><caption>Rates</caption>{row}</table>"
            f"<table><caption>Rates</caption>{row}</table><table id='Links'>{row}</table>"
        )
        names = [dataset.name for dataset in TableExtractor().extract(PAGES.inline(html))]
        assert names == ["Table 1", "Rates", "Rates 2", "Links 2"]

    def test_first_row_of_header_cells_is_the_header(self) -> None:
        """Without ``thead``, a first row made only of ``th`` cells names the columns."""
        html = (
            "<table><tr><th>City</th><th>Code</th></tr>"
            "<tr><td>Oslo</td><td>OSL</td></tr></table>"
        )
        table = TableExtractor().extract(PAGES.inline(html))[0]
        assert table.columns == (PAGE_URL_COLUMN, "City", "Code")
        assert [row[1:] for row in table.rows] == [("Oslo", "OSL")]

    def test_blank_and_repeated_header_names_are_made_unique(self) -> None:
        """Blank names become ``Column i``; repeats, ``page_url`` included, get a number."""
        html = (
            "<table><thead><tr><th>Name</th><th> </th><th>Name</th><th>page_url</th></tr>"
            "</thead><tr><td>a</td><td>b</td><td>c</td><td>d</td></tr></table>"
        )
        table = TableExtractor().extract(PAGES.inline(html))[0]
        assert table.columns == (PAGE_URL_COLUMN, "Name", "Column 2", "Name 2", "page_url 2")

    def test_header_repeating_one_name_is_numbered_in_order(self) -> None:
        """A name repeated many times becomes ``Name``, ``Name 2``, ... without a gap."""
        count = MAX_COLUMNS_PER_DATASET - 1
        header = "<th>Name</th>" * count
        cells = "<td>x</td>" * count
        html = f"<table><thead><tr>{header}</tr></thead><tr>{cells}</tr></table>"
        table = TableExtractor().extract(PAGES.inline(html))[0]
        expected = ("Name", *(f"Name {number}" for number in range(2, count + 1)))
        assert table.columns == (PAGE_URL_COLUMN, *expected)

    def test_numbering_skips_names_the_header_already_has(self) -> None:
        """A written ``Name 2`` is kept, so the second plain ``Name`` becomes ``Name 3``."""
        html = (
            "<table><thead><tr><th>Name 2</th><th>Name</th><th>Name</th><th>Name</th></tr>"
            "</thead><tr><td>a</td><td>b</td><td>c</td><td>d</td></tr></table>"
        )
        table = TableExtractor().extract(PAGES.inline(html))[0]
        assert table.columns == (PAGE_URL_COLUMN, "Name 2", "Name", "Name 3", "Name 4")

    def test_many_tables_of_one_name_are_numbered_in_order(self) -> None:
        """Tables sharing a caption are numbered like columns, up to the dataset limit."""
        table = "<table><caption>Rates</caption><tr><td>x</td></tr></table>"
        page = PAGES.inline(table * MAX_DATASETS)
        names = [dataset.name for dataset in TableExtractor().extract(page)]
        assert names == ["Rates", *(f"Rates {number}" for number in range(2, MAX_DATASETS + 1))]

    def test_column_limit_is_reached_with_page_url(self) -> None:
        """``MAX_COLUMNS_PER_DATASET - 1`` table columns plus ``page_url`` fit exactly."""
        cells = "<td>x</td>" * (MAX_COLUMNS_PER_DATASET - 1)
        table = TableExtractor().extract(PAGES.inline(f"<table><tr>{cells}</tr></table>"))[0]
        assert len(table.columns) == MAX_COLUMNS_PER_DATASET

    @pytest.mark.parametrize("with_header", [True, False])
    def test_table_wider_than_the_column_limit_raises(self, with_header: bool) -> None:
        """One column more than fits is refused with ``DataLimitError``, header or not."""
        width = MAX_COLUMNS_PER_DATASET
        header = f"<tr>{'<th>h</th>' * width}</tr>" if with_header else ""
        html = f"<table>{header}<tr>{'<td>x</td>' * width}</tr></table>"
        with pytest.raises(DataLimitError, match=str(MAX_COLUMNS_PER_DATASET)):
            TableExtractor().extract(PAGES.inline(html))

    def test_long_rows_are_cut_to_the_header_width(self) -> None:
        """Cells past the last header cell are dropped."""
        html = "<table><tr><th>A</th></tr><tr><td>1</td><td>extra</td></tr></table>"
        table = TableExtractor().extract(PAGES.inline(html))[0]
        assert table.rows == ((PAGES.url("inline.html"), "1"),)

    def test_nested_table_is_its_own_dataset(self) -> None:
        """A table inside a cell is not flattened into the outer table."""
        html = (
            "<table id='outer'><tr><td>left</td><td>before"
            "<table id='inner'><tr><td>in 1</td></tr><tr><td>in 2</td></tr></table>"
            "after</td></tr></table>"
        )
        outer, inner = TableExtractor().extract(PAGES.inline(html))
        assert [row[1:] for row in outer.rows] == [("left", "before after")]
        assert [row[1:] for row in inner.rows] == [("in 1",), ("in 2",)]

    def test_malformed_table_is_repaired(self) -> None:
        """Unclosed cells and rows are read the way the parser repairs them."""
        html = "<table><tr><td>a<td>b<tr><td>c</table"
        table = TableExtractor().extract(PAGES.inline(html))[0]
        assert [row[1:] for row in table.rows] == [("a", "b"), ("c", "")]

    def test_table_without_data_rows_gives_nothing(self) -> None:
        """A table with only a header, or no rows at all, is not a dataset."""
        html = "<table><thead><tr><th>A</th></tr></thead></table><table></table>"
        assert TableExtractor().extract(PAGES.inline(html)) == ()

    def test_page_without_tables_gives_nothing(self) -> None:
        """The empty page gives an empty tuple, not an empty dataset."""
        assert TableExtractor().extract(PAGES.page("empty.html")) == ()

    def test_too_many_tables_raise_data_limit_error(self) -> None:
        """More than ``MAX_DATASETS`` tables on one page is refused."""
        html = "<table><tr><td>x</td></tr></table>" * (MAX_DATASETS + 1)
        with pytest.raises(DataLimitError, match="tables"):
            TableExtractor().extract(PAGES.inline(html))
