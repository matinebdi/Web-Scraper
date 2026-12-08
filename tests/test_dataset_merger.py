from typing import Final

import pytest
from scrapelab.core.crawl.dataset_merger import DatasetMerger
from scrapelab.core.errors import DataLimitError
from scrapelab.core.extractors.selector_extractor import SelectorExtractor
from scrapelab.core.limits import MAX_COLUMNS_PER_DATASET, MAX_DATASETS, MAX_ROWS_PER_DATASET
from scrapelab.core.models import PAGE_URL_COLUMN, Dataset, DatasetKind, FieldSpec

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()
PAGE_ONE: Final[str] = "https://example.com/1"
PAGE_TWO: Final[str] = "https://example.com/2"
LISTING_PAGES: Final[tuple[str, ...]] = (
    "listing/page-1.html",
    "listing/page-2.html",
    "listing/page-3.html",
)


class TestDatasetMerger:
    """Behaviour of DatasetMerger across pages and at its limits."""

    def _links(self, page_url: str, count: int) -> Dataset:
        """A ``Links`` dataset with ``count`` rows found on one page."""
        rows = tuple((page_url, f"t{index}", f"u{index}") for index in range(count))
        return Dataset("Links", DatasetKind.LINKS, (PAGE_URL_COLUMN, "text", "url"), rows)

    def _wide(self, prefix: str, width: int) -> Dataset:
        """A one-row table dataset named ``Wide`` with ``width`` columns named by ``prefix``."""
        columns = tuple(f"{prefix}{index}" for index in range(width))
        row = (PAGE_ONE, *("x" for _ in columns))
        return Dataset("Wide", DatasetKind.TABLE, (PAGE_URL_COLUMN, *columns), (row,))

    def _table(self, name: str, rows: int = 1) -> Dataset:
        """A one-column table dataset."""
        cells = tuple((PAGE_ONE, str(index)) for index in range(rows))
        return Dataset(name, DatasetKind.TABLE, (PAGE_URL_COLUMN, "value"), cells)

    def test_empty_merger(self) -> None:
        """Nothing added means nothing merged and no rows."""
        merger = DatasetMerger()
        assert merger.merged() == ()
        assert merger.row_count == 0

    def test_same_name_is_appended_in_first_seen_order(self) -> None:
        """Rows of a later page follow those of the earlier page; name order is kept."""
        merger = DatasetMerger()
        merger.add((self._links(PAGE_ONE, 2), self._table("Prices")))
        merger.add((self._table("Prices"), self._links(PAGE_TWO, 1)))
        links, prices = merger.merged()
        assert (links.name, prices.name) == ("Links", "Prices")
        assert [row[0] for row in links.rows] == [PAGE_ONE, PAGE_ONE, PAGE_TWO]
        assert len(prices.rows) == 2
        assert merger.row_count == 5

    def test_different_columns_are_united(self) -> None:
        """New columns are added at the end, and missing cells are empty."""
        first = Dataset(
            "T", DatasetKind.TABLE, (PAGE_URL_COLUMN, "a", "b"), ((PAGE_ONE, "1", "2"),)
        )
        second = Dataset(
            "T", DatasetKind.TABLE, (PAGE_URL_COLUMN, "c", "a"), ((PAGE_TWO, "3", "4"),)
        )
        merger = DatasetMerger()
        merger.add((first,))
        merger.add((second,))
        (merged,) = merger.merged()
        assert merged.columns == (PAGE_URL_COLUMN, "a", "b", "c")
        assert merged.rows == ((PAGE_ONE, "1", "2", ""), (PAGE_TWO, "4", "", "3"))

    def test_rows_past_the_limit_raise_and_keep_earlier_rows(self) -> None:
        """A page that would pass ``MAX_ROWS_PER_DATASET`` adds nothing at all."""
        merger = DatasetMerger()
        merger.add((self._links(PAGE_ONE, MAX_ROWS_PER_DATASET),))
        with pytest.raises(DataLimitError, match="Links"):
            merger.add((self._table("Fine"), self._links(PAGE_TWO, 1)))
        (links,) = merger.merged()
        assert len(links.rows) == MAX_ROWS_PER_DATASET
        assert merger.row_count == MAX_ROWS_PER_DATASET

    def test_same_name_twice_in_one_call_counts_together(self) -> None:
        """Two datasets of one name on one page are both counted against the limit."""
        half = MAX_ROWS_PER_DATASET // 2 + 1
        merger = DatasetMerger()
        with pytest.raises(DataLimitError):
            merger.add((self._links(PAGE_ONE, half), self._links(PAGE_ONE, half)))
        assert merger.merged() == ()

    def test_names_past_the_limit_are_left_out_and_held_names_still_grow(self) -> None:
        """A new name past ``MAX_DATASETS`` is left out; a held name still receives rows."""
        merger = DatasetMerger()
        assert merger.add(tuple(self._table(f"T{index}") for index in range(MAX_DATASETS))) == ()
        extra = self._table("One too many")
        left_out = merger.add((self._table("T0"), extra))
        assert left_out == (extra,)
        merged = merger.merged()
        assert len(merged) == MAX_DATASETS
        assert [dataset.name for dataset in merged] == [f"T{n}" for n in range(MAX_DATASETS)]
        assert len(merged[0].rows) == 2
        assert merger.row_count == MAX_DATASETS + 1

    def test_tables_give_way_to_every_other_kind_on_a_full_page(self) -> None:
        """Other kinds are kept first, then the tables that fit, in page order."""
        tables = tuple(self._table(f"Table {n}") for n in range(1, MAX_DATASETS + 6))
        links = self._links(PAGE_ONE, 3)
        merger = DatasetMerger()
        left_out = merger.add((links, *tables))
        assert left_out == tables[MAX_DATASETS - 1 :]
        names = [dataset.name for dataset in merger.merged()]
        assert names == ["Links", *(f"Table {n}" for n in range(1, MAX_DATASETS))]

    def test_other_kinds_after_the_tables_on_the_page_still_fit(self) -> None:
        """A list found after the tables takes its place before them; tab order is page order."""
        tables = tuple(self._table(f"Table {n}") for n in range(1, MAX_DATASETS + 2))
        links = self._links(PAGE_ONE, 1)
        merger = DatasetMerger()
        left_out = merger.add((*tables, links))
        assert left_out == tables[MAX_DATASETS - 1 :]
        names = [dataset.name for dataset in merger.merged()]
        assert names[-1] == "Links"
        assert names[:-1] == [f"Table {n}" for n in range(1, MAX_DATASETS)]

    def test_new_list_on_a_later_page_is_left_out_when_the_run_is_full(self) -> None:
        """Once ``MAX_DATASETS`` names are held, a new list of any kind is left out too."""
        merger = DatasetMerger()
        merger.add(tuple(self._table(f"T{index}") for index in range(MAX_DATASETS)))
        links = self._links(PAGE_TWO, 2)
        assert merger.add((links, self._table("T1"))) == (links,)
        assert "Links" not in {dataset.name for dataset in merger.merged()}
        assert merger.row_count == MAX_DATASETS + 1

    def test_left_out_datasets_are_not_checked_against_the_row_limit(self) -> None:
        """A left-out dataset cannot make the page fail the row or column limits."""
        merger = DatasetMerger()
        merger.add(tuple(self._table(f"T{index}") for index in range(MAX_DATASETS)))
        huge = self._table("Huge", MAX_ROWS_PER_DATASET + 1)
        assert merger.add((huge,)) == (huge,)
        assert merger.row_count == MAX_DATASETS

    def test_columns_united_past_the_limit_raise_and_keep_earlier_data(self) -> None:
        """Two pages whose columns together pass ``MAX_COLUMNS_PER_DATASET`` add nothing more."""
        half = MAX_COLUMNS_PER_DATASET // 2
        merger = DatasetMerger()
        merger.add((self._wide("a", half),))
        with pytest.raises(DataLimitError, match=str(MAX_COLUMNS_PER_DATASET)):
            merger.add((self._table("Fine"), self._wide("b", half)))
        (wide,) = merger.merged()
        assert len(wide.columns) == half + 1
        assert merger.row_count == 1

    def test_columns_united_up_to_the_limit_are_accepted(self) -> None:
        """Exactly ``MAX_COLUMNS_PER_DATASET`` united columns, ``page_url`` included, fit."""
        half = (MAX_COLUMNS_PER_DATASET - 1) // 2
        rest = MAX_COLUMNS_PER_DATASET - 1 - half
        merger = DatasetMerger()
        merger.add((self._wide("a", half),))
        merger.add((self._wide("b", rest),))
        (wide,) = merger.merged()
        assert len(wide.columns) == MAX_COLUMNS_PER_DATASET

    def test_same_name_of_another_kind_is_refused(self) -> None:
        """A name keeps the kind it was first seen with; a clash is a ``ValueError``.

        It is not a ``ScraperError``: the extractors keep their names apart, so a clash
        is a programming error and must not end a run quietly as ``FAILED``.
        """
        merger = DatasetMerger()
        merger.add((self._table("Links"),))
        with pytest.raises(ValueError, match="TABLE"):
            merger.add((self._links(PAGE_ONE, 1),))
        assert merger.row_count == 1

    def test_twelve_records_over_the_three_listing_pages(self) -> None:
        """The cards of all three listing pages merge into one dataset of 12 records."""
        extractor = SelectorExtractor(
            "article.card", (FieldSpec("title", "h2.title", ""), FieldSpec("link", "a", "href"))
        )
        merger = DatasetMerger()
        for number, path in enumerate(LISTING_PAGES, start=1):
            merger.add(extractor.extract(PAGES.page(path, number)))
        (records,) = merger.merged()
        assert len(records.rows) == 12
        assert merger.row_count == 12
        assert len({row[2] for row in records.rows}) == 12
        assert records.rows[-1][1:] == ("Bamboo Tray", PAGES.url("listing/item-12.html"))
        assert records.rows[4][0] == PAGES.url("listing/page-2.html")
