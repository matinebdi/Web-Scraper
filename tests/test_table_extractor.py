import logging
import time
from typing import Final

import pytest
from scrapelab.core.errors import DataLimitError
from scrapelab.core.extractors.table_extractor import TableExtractor
from scrapelab.core.limits import (
    MAX_COLUMNS_PER_DATASET,
    MAX_DATASETS,
    MAX_ROWS_PER_DATASET,
    MAX_TABLE_DEPTH,
    MAX_TABLES_PER_PAGE,
)
from scrapelab.core.models import PAGE_URL_COLUMN, DatasetKind

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()
EXTRACTOR_LOGGER: Final[str] = "scrapelab.core.extractors.table_extractor"
QUICK_SECONDS: Final[float] = 12.0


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

    def test_more_tables_than_a_run_holds_are_all_read(self) -> None:
        """More than ``MAX_DATASETS`` tables on one page are all given, in page order.

        Which of them a run keeps is the merger's decision, not a failure of the page.
        """
        html = "<table><tr><td>x</td></tr></table>" * (MAX_DATASETS + 1)
        tables = TableExtractor().extract(PAGES.inline(html))
        names = [dataset.name for dataset in tables]
        assert names == [f"Table {number}" for number in range(1, MAX_DATASETS + 2)]

    def test_text_nodes_of_a_cell_are_joined_with_spaces(self) -> None:
        """Text around child elements and comments is read in order, a space between parts."""
        html = "<table><tr><td> a<b>b</b>c<!-- note -->d <i>e<br>f</i></td></tr></table>"
        table = TableExtractor().extract(PAGES.inline(html))[0]
        assert [row[1:] for row in table.rows] == [("a b c d e f",)]

    def test_more_tables_than_are_inspected_raise_data_limit_error(self) -> None:
        """A page with more than ``MAX_TABLES_PER_PAGE`` tables is refused before reading."""
        empty = "<table></table>"
        assert TableExtractor().extract(PAGES.inline(empty * MAX_TABLES_PER_PAGE)) == ()
        html = empty * (MAX_TABLES_PER_PAGE + 1)
        with pytest.raises(DataLimitError, match=str(MAX_TABLES_PER_PAGE)):
            TableExtractor().extract(PAGES.inline(html))

    def test_tables_nested_too_deep_are_skipped_and_logged(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Tables deeper than ``MAX_TABLE_DEPTH`` give no dataset and one logged warning."""
        depth = MAX_TABLE_DEPTH + 2
        html = "<table><tr><td>x" * depth
        with caplog.at_level(logging.WARNING, logger=EXTRACTOR_LOGGER):
            datasets = TableExtractor().extract(PAGES.inline(html))
        assert len(datasets) == MAX_TABLE_DEPTH
        assert [record.levelno for record in caplog.records] == [logging.WARNING]
        assert "skipped 2 tables" in caplog.records[0].getMessage()

    def test_rows_past_the_limit_raise_while_the_table_is_read(self) -> None:
        """One data row more than ``MAX_ROWS_PER_DATASET`` is refused."""
        html = "<table>" + "<tr><td>a" * (MAX_ROWS_PER_DATASET + 1) + "</table>"
        with pytest.raises(DataLimitError, match=str(MAX_ROWS_PER_DATASET)):
            TableExtractor().extract(PAGES.inline(html))


class TestTableExtractorWorkIsBounded:
    """Hostile pages finish quickly, with a result or ``DataLimitError``, and big tables work.

    The bound ``QUICK_SECONDS`` only tells seconds from minutes: before the work was
    bounded these pages took minutes. Alone the cases take 3 to 5 s on the development
    machine, and up to twice that in the middle of the whole suite.
    """

    @pytest.mark.parametrize(
        "html",
        [
            pytest.param("<table><tr><th>x" * 2_000, id="2000-nested-header-cells"),
            pytest.param("<table><tr><td>x" * 4_000, id="4000-nested-data-cells"),
            pytest.param("<table>" + "<tr><td>a" * 544_000 + "</table>", id="544000-rows"),
            pytest.param(
                "<table>" + ("<tr>" + "<td>" * 400) * 2_501 + "</table>", id="1000400-cells"
            ),
        ],
    )
    def test_hostile_page_is_refused_quickly(self, html: str) -> None:
        """Deep nesting, too many rows or too many cells end in ``DataLimitError`` in time."""
        began = time.perf_counter()
        with pytest.raises(DataLimitError):
            TableExtractor().extract(PAGES.inline(html))
        assert time.perf_counter() - began < QUICK_SECONDS

    def test_wide_table_of_many_rows_is_read_quickly(self) -> None:
        """A 2.3 MB table of 499 columns and 900 rows gives its dataset in time."""
        header = "<tr>" + "<th>h</th>" * 499 + "</tr>"
        html = "<table>" + header + ("<tr>" + "<td>v" * 499 + "</tr>") * 900 + "</table>"
        began = time.perf_counter()
        (table,) = TableExtractor().extract(PAGES.inline(html))
        assert time.perf_counter() - began < QUICK_SECONDS
        assert (len(table.columns), len(table.rows)) == (MAX_COLUMNS_PER_DATASET, 900)
        assert table.rows[-1][-1] == "v"

    def test_large_legitimate_table_is_read_correctly(self) -> None:
        """A 3.5 MB table of 300 columns and 2000 rows keeps every cell in its place."""
        header = "".join(f"<th>c{column}" for column in range(300))
        rows = "".join(
            "<tr>" + "".join(f"<td>{(row + column) % 97}" for column in range(300))
            for row in range(2_000)
        )
        html = f"<table><thead><tr>{header}</tr></thead><tbody>{rows}</tbody></table>"
        began = time.perf_counter()
        (table,) = TableExtractor().extract(PAGES.inline(html))
        assert time.perf_counter() - began < QUICK_SECONDS
        assert table.columns[1:4] == ("c0", "c1", "c2")
        assert len(table.rows) == 2_000
        assert table.rows[1_999][1:3] == (str(1_999 % 97), str(2_000 % 97))
        assert table.rows[0][-1] == str(299 % 97)
