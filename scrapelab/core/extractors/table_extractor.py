from typing import Final

from parsel import Selector

from scrapelab.core.errors import DataLimitError
from scrapelab.core.extractors.extractor import Extractor
from scrapelab.core.extractors.heading_extractor import HEADINGS_DATASET_NAME
from scrapelab.core.extractors.image_extractor import IMAGES_DATASET_NAME
from scrapelab.core.extractors.json_ld_extractor import JSON_LD_DATASET_NAME
from scrapelab.core.extractors.link_extractor import LINKS_DATASET_NAME
from scrapelab.core.extractors.metadata_extractor import METADATA_DATASET_NAME
from scrapelab.core.extractors.selector_extractor import RECORDS_DATASET_NAME
from scrapelab.core.limits import MAX_COLUMNS_PER_DATASET, MAX_DATASETS
from scrapelab.core.models import PAGE_URL_COLUMN, Dataset, DatasetKind, FetchedPage

RESERVED_DATASET_NAMES: Final[frozenset[str]] = frozenset(
    {
        LINKS_DATASET_NAME,
        IMAGES_DATASET_NAME,
        HEADINGS_DATASET_NAME,
        METADATA_DATASET_NAME,
        JSON_LD_DATASET_NAME,
        RECORDS_DATASET_NAME,
    }
)
TABLE_XPATH: Final[str] = "//table"
CAPTION_XPATH: Final[str] = "./caption"
HEAD_ROW_XPATH: Final[str] = "./thead/tr"
BODY_ROWS_AFTER_HEAD_XPATH: Final[str] = (
    "./thead/tr[position() > 1] | ./tr | ./tbody/tr | ./tfoot/tr"
)
ALL_ROWS_XPATH: Final[str] = "./tr | ./thead/tr | ./tbody/tr | ./tfoot/tr"
CELL_XPATH: Final[str] = "./th | ./td"
DATA_CELL_XPATH: Final[str] = "./td"
TABLE_DEPTH_XPATH: Final[str] = "count(ancestor-or-self::table)"
OWN_TEXT_XPATH: Final[str] = ".//text()[count(ancestor::table) = $depth]"
UNNAMED_TABLE: Final[str] = "Table {number}"
UNNAMED_COLUMN: Final[str] = "Column {number}"
FIRST_SUFFIX: Final[int] = 2


class TableExtractor(Extractor):
    """Turns each HTML table on a page into one dataset.

    A table is named by its caption, else its ``id``, else ``Table N`` with N its position
    among the page's tables, counted from 1. Names are made unique within the page by
    adding `` 2``, `` 3``, ...; the names other extractors use (``Links``, ``Records``,
    ...) count as taken, so a table never merges into their datasets.

    The header is the first row of ``thead``, or else a first row made only of ``th``
    cells; without one the columns are ``Column 1`` to ``Column n``, n being the widest
    row. A blank header cell becomes ``Column i``, and repeated names (``page_url``
    included) get a number. Every row is padded with empty cells or cut to the header's
    width; rows without cells are dropped, and so is a table with no data row. A table
    whose dataset would have more than ``MAX_COLUMNS_PER_DATASET`` columns, ``page_url``
    included, is refused with ``DataLimitError``.

    Making names unique takes time in proportion to the number of names: each repeated
    name remembers the next number to try, so a header that repeats one name many times
    is not searched again from `` 2`` for every copy.

    A table inside a cell of another table is its own dataset; its text is left out of
    the outer cell, and its rows never become rows of the outer table. ``colspan`` and
    ``rowspan`` are not expanded.
    """

    def extract(self, page: FetchedPage) -> tuple[Dataset, ...]:
        """Turn every table of one page that has a data row into a dataset.

        Args:
            page: The downloaded page.

        Returns:
            One dataset of kind ``TABLE`` per table with data, in document order; none
            when the page has no such table.

        Raises:
            ExtractionError: If the page cannot be parsed.
            DataLimitError: If the page has more than ``MAX_DATASETS`` tables with data,
                or a table has more than ``MAX_ROWS_PER_DATASET`` rows or would give a
                dataset of more than ``MAX_COLUMNS_PER_DATASET`` columns.
        """
        datasets: list[Dataset] = []
        used_names: set[str] = set(RESERVED_DATASET_NAMES)
        next_suffixes: dict[str, int] = {}
        for number, table in enumerate(self._parse(page).xpath(TABLE_XPATH), start=1):
            header, body = self._split_rows(table)
            if not body:
                continue
            if len(datasets) >= MAX_DATASETS:
                raise DataLimitError(f"{page.url} has more than {MAX_DATASETS} tables")
            name = self._unique(self._table_name(table, number), used_names, next_suffixes)
            datasets.append(self._table_dataset(page, name, header, body))
        return tuple(datasets)

    def _split_rows(self, table: Selector) -> tuple[list[str] | None, list[list[str]]]:
        """The header cells of a table, or None, and the cells of each data row."""
        head = table.xpath(HEAD_ROW_XPATH)
        if head:
            rows = [self._cells(row) for row in table.xpath(BODY_ROWS_AFTER_HEAD_XPATH)]
            return self._cells(head[0]), [row for row in rows if row]
        all_rows = table.xpath(ALL_ROWS_XPATH)
        if all_rows and not all_rows[0].xpath(DATA_CELL_XPATH) and all_rows[0].xpath(CELL_XPATH):
            rows = [self._cells(row) for row in all_rows[1:]]
            return self._cells(all_rows[0]), [row for row in rows if row]
        rows = [self._cells(row) for row in all_rows]
        return None, [row for row in rows if row]

    def _cells(self, row: Selector) -> list[str]:
        """Text of each cell of one row, without the text of tables nested in a cell."""
        cells: list[str] = []
        for cell in row.xpath(CELL_XPATH):
            depth = cell.xpath(TABLE_DEPTH_XPATH).get(default="0")
            texts = cell.xpath(OWN_TEXT_XPATH, depth=float(depth)).getall()
            cells.append(" ".join(" ".join(texts).split()))
        return cells

    def _table_name(self, table: Selector, number: int) -> str:
        """The caption, else the ``id``, else ``Table N``."""
        caption = table.xpath(CAPTION_XPATH)
        if caption and self._text(caption[0]):
            return self._text(caption[0])
        table_id = " ".join(table.attrib.get("id", "").split())
        return table_id or UNNAMED_TABLE.format(number=number)

    def _table_dataset(
        self, page: FetchedPage, name: str, header: list[str] | None, body: list[list[str]]
    ) -> Dataset:
        """Build the dataset of one table, fitting every row to the header's width.

        Raises:
            DataLimitError: If the table has more than ``MAX_ROWS_PER_DATASET`` rows, or
                its dataset would have more than ``MAX_COLUMNS_PER_DATASET`` columns.
        """
        width = len(header) if header else max(len(row) for row in body)
        if width + 1 > MAX_COLUMNS_PER_DATASET:
            message = f"table {name!r} on {page.url} has {width} columns; with page_url"
            raise DataLimitError(f"{message} that is more than {MAX_COLUMNS_PER_DATASET}")
        columns = self._column_names(header or [], width)
        rows: list[tuple[str, ...]] = []
        for cells in body:
            fitted = (cells + [""] * width)[:width]
            self._add_row(rows, tuple(fitted), name)
        return self._dataset(page, name, DatasetKind.TABLE, columns, rows)

    def _column_names(self, header: list[str], width: int) -> tuple[str, ...]:
        """Unique, non-blank column names for ``width`` columns, ``page_url`` excluded."""
        used: set[str] = {PAGE_URL_COLUMN}
        next_suffixes: dict[str, int] = {}
        names: list[str] = []
        for index in range(width):
            given = header[index] if index < len(header) else ""
            base = given or UNNAMED_COLUMN.format(number=index + 1)
            names.append(self._unique(base, used, next_suffixes))
        return tuple(names)

    def _unique(self, base: str, used: set[str], next_suffixes: dict[str, int]) -> str:
        """Claim ``base`` when it is free, else the first free ``base 2``, ``base 3``, ...

        The chosen name is added to ``used``. ``next_suffixes`` remembers, per base, the
        number after the last one handed out, so a base repeated n times costs about n
        look-ups in all instead of n squared.
        """
        if base not in used:
            used.add(base)
            return base
        first = next_suffixes.get(base, FIRST_SUFFIX)
        for suffix in range(first, first + len(used) + 1):
            candidate = f"{base} {suffix}"
            if candidate not in used:
                used.add(candidate)
                next_suffixes[base] = suffix + 1
                return candidate
        raise AssertionError(f"no free name for {base!r} among {len(used)} names")
