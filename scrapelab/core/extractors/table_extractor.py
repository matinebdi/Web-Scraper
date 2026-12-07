import logging
from typing import Any, Final

from parsel import Selector

from scrapelab.core.errors import DataLimitError
from scrapelab.core.extractors.extractor import Extractor
from scrapelab.core.extractors.heading_extractor import HEADINGS_DATASET_NAME
from scrapelab.core.extractors.image_extractor import IMAGES_DATASET_NAME
from scrapelab.core.extractors.json_ld_extractor import JSON_LD_DATASET_NAME
from scrapelab.core.extractors.link_extractor import LINKS_DATASET_NAME
from scrapelab.core.extractors.metadata_extractor import METADATA_DATASET_NAME
from scrapelab.core.extractors.selector_extractor import RECORDS_DATASET_NAME
from scrapelab.core.limits import (
    MAX_COLUMNS_PER_DATASET,
    MAX_DATASETS,
    MAX_RESPONSE_BYTES,
    MAX_TABLE_CELLS_PER_PAGE,
    MAX_TABLE_DEPTH,
    MAX_TABLES_PER_PAGE,
)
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
TABLE_COUNT_XPATH: Final[str] = "count(//table)"
CAPTION_XPATH: Final[str] = "./caption"
TABLE_DEPTH_XPATH: Final[str] = "count(ancestor-or-self::table)"
TABLE_TAG: Final[str] = "table"
HEAD_TAG: Final[str] = "thead"
ROW_TAG: Final[str] = "tr"
ROW_GROUP_TAGS: Final[frozenset[str]] = frozenset({"tbody", "tfoot"})
CELL_TAGS: Final[frozenset[str]] = frozenset({"th", "td"})
HEADER_CELL_TAG: Final[str] = "th"
DATA_CELL_TAG: Final[str] = "td"
# A page within MAX_RESPONSE_BYTES characters has fewer nodes than characters, and the walk
# through one cell takes one step per node and one per text after a node, so it never
# reaches this bound; the bound only makes the end of the loop visible.
MAX_CELL_WALK_STEPS: Final[int] = 2 * MAX_RESPONSE_BYTES
UNNAMED_TABLE: Final[str] = "Table {number}"
UNNAMED_COLUMN: Final[str] = "Column {number}"
FIRST_SUFFIX: Final[int] = 2
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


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

    The work is bounded, so a small hostile page cannot keep the extractor busy. The text
    of each table is read in one walk through its rows and cells that steps over nested
    tables, so reading a page takes time in proportion to its size. A page with more than
    ``MAX_TABLES_PER_PAGE`` tables (nested ones included) is refused before any is read;
    reading stops with ``DataLimitError`` once the page's tables have given more than
    ``MAX_TABLE_CELLS_PER_PAGE`` cells, or one table more than ``MAX_ROWS_PER_DATASET``
    data rows. A table nested more than ``MAX_TABLE_DEPTH`` tables deep is not read: it
    gives no dataset, and a warning naming how many were skipped goes to Python's
    ``logging`` (logger ``scrapelab.core.extractors.table_extractor``).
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
            DataLimitError: If the page has more than ``MAX_TABLES_PER_PAGE`` tables, more
                than ``MAX_DATASETS`` tables with data, or more than
                ``MAX_TABLE_CELLS_PER_PAGE`` cells in its tables, or a table has more than
                ``MAX_ROWS_PER_DATASET`` rows or would give a dataset of more than
                ``MAX_COLUMNS_PER_DATASET`` columns.
        """
        document = self._parse(page)
        self._check_table_count(document, page.url)
        datasets: list[Dataset] = []
        used_names: set[str] = set(RESERVED_DATASET_NAMES)
        next_suffixes: dict[str, int] = {}
        cells_left = MAX_TABLE_CELLS_PER_PAGE
        too_deep = 0
        for number, table in enumerate(document.xpath(TABLE_XPATH), start=1):
            if self._depth(table) > MAX_TABLE_DEPTH:
                too_deep += 1
                continue
            name = self._table_name(table, number)
            header, body, cells_left = self._split_rows(table.root, name, cells_left, page.url)
            if not body:
                continue
            if len(datasets) >= MAX_DATASETS:
                raise DataLimitError(f"{page.url} has more than {MAX_DATASETS} tables")
            unique = self._unique(name, used_names, next_suffixes)
            datasets.append(self._table_dataset(page, unique, header, body))
        if too_deep:
            message = "skipped %d tables on %s nested more than %d tables deep"
            LOGGER.warning(message, too_deep, page.url, MAX_TABLE_DEPTH)
        return tuple(datasets)

    def _check_table_count(self, document: Selector, page_url: str) -> None:
        """Refuse a page with more tables than are inspected, before any is read.

        Raises:
            DataLimitError: If the page has more than ``MAX_TABLES_PER_PAGE`` tables.
        """
        count = float(document.xpath(TABLE_COUNT_XPATH).get(default="0"))
        if count > MAX_TABLES_PER_PAGE:
            message = f"{page_url} has {count:.0f} tables, nested ones included; more than"
            raise DataLimitError(f"{message} {MAX_TABLES_PER_PAGE} are not read")

    def _depth(self, table: Selector) -> int:
        """How many tables deep a table sits: 1 for a table that is in no other table."""
        return round(float(table.xpath(TABLE_DEPTH_XPATH).get(default="1")))

    def _split_rows(
        self, table: Any, name: str, cells_left: int, page_url: str
    ) -> tuple[tuple[str, ...] | None, list[tuple[str, ...]], int]:
        """Read the header cells of a table, or None, and the cells of each data row.

        Args:
            table: The lxml element behind the table's ``Selector``.
            name: The table's name, for the error messages.
            cells_left: How many more cells the page's tables may give.
            page_url: Address of the page, for the error messages.

        Returns:
            The header cells or None, the cells of every data row that has cells, and how
            many cells the page's tables may still give after this one.

        Raises:
            DataLimitError: If the table has more than ``MAX_ROWS_PER_DATASET`` data rows,
                or the page's tables more than ``MAX_TABLE_CELLS_PER_PAGE`` cells.
        """
        head, rows = self._row_elements(table)
        if head is None and rows and self._is_header_row(rows[0]):
            head, rows = rows[0], rows[1:]
        header: tuple[str, ...] | None = None
        if head is not None:
            header, cells_left = self._cells(head, cells_left, page_url)
        body: list[tuple[str, ...]] = []
        for row in rows:
            cells, cells_left = self._cells(row, cells_left, page_url)
            if cells:
                self._add_row(body, cells, name)
        return header, body, cells_left

    def _row_elements(self, table: Any) -> tuple[Any | None, list[Any]]:
        """Find the first row of ``thead``, or None, and the other rows, in document order.

        The rows are those of ``thead`` after the first of each, and those directly in the
        table, in ``tbody`` and in ``tfoot``; rows of nested tables are not among them.
        """
        head: Any | None = None
        rows: list[Any] = []
        for child in table:
            if child.tag == ROW_TAG:
                rows.append(child)
            elif child.tag == HEAD_TAG:
                head_rows = [row for row in child if row.tag == ROW_TAG]
                head = head if head is not None or not head_rows else head_rows[0]
                rows.extend(head_rows[1:])
            elif child.tag in ROW_GROUP_TAGS:
                rows.extend(row for row in child if row.tag == ROW_TAG)
        return head, rows

    def _is_header_row(self, row: Any) -> bool:
        """Whether a row has ``th`` cells and no ``td`` cell."""
        tags = {child.tag for child in row}
        return HEADER_CELL_TAG in tags and DATA_CELL_TAG not in tags

    def _cells(self, row: Any, cells_left: int, page_url: str) -> tuple[tuple[str, ...], int]:
        """Read the text of each cell of one row, counting the cells against the page's limit.

        Returns:
            The text of each cell, and how many cells the page's tables may still give.

        Raises:
            DataLimitError: If the row has more cells than the page's tables may still give.
        """
        cells = [child for child in row if child.tag in CELL_TAGS]
        if len(cells) > cells_left:
            message = f"the tables on {page_url} have more than {MAX_TABLE_CELLS_PER_PAGE}"
            raise DataLimitError(f"{message} cells")
        return tuple(self._own_text(cell, page_url) for cell in cells), cells_left - len(cells)

    def _own_text(self, cell: Any, page_url: str) -> str:
        """Text of one cell with runs of whitespace made single, nested tables left out.

        The text nodes are joined with a space in document order. The walk uses an explicit
        stack of elements still to open and texts still to add, and never enters a nested
        table, whose tail text still belongs to the cell.

        Raises:
            DataLimitError: If the cell holds more than ``MAX_CELL_WALK_STEPS`` nodes.
        """
        if len(cell) == 0:
            return " ".join((cell.text or "").split())
        texts: list[str] = [cell.text or ""]
        pending: list[Any] = list(reversed(cell))
        for _ in range(MAX_CELL_WALK_STEPS):
            if not pending:
                return " ".join(" ".join(texts).split())
            node = pending.pop()
            if isinstance(node, str):
                texts.append(node)
                continue
            pending.append(node.tail or "")
            if isinstance(node.tag, str) and node.tag != TABLE_TAG:
                texts.append(node.text or "")
                pending.extend(reversed(node))
        raise DataLimitError(f"a table cell on {page_url} holds too many elements to read")

    def _table_name(self, table: Selector, number: int) -> str:
        """The caption, else the ``id``, else ``Table N``."""
        caption = table.xpath(CAPTION_XPATH)
        if caption and self._text(caption[0]):
            return self._text(caption[0])
        table_id = " ".join(table.attrib.get("id", "").split())
        return table_id or UNNAMED_TABLE.format(number=number)

    def _table_dataset(
        self,
        page: FetchedPage,
        name: str,
        header: tuple[str, ...] | None,
        body: list[tuple[str, ...]],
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
        columns = self._column_names(header or (), width)
        rows: list[tuple[str, ...]] = []
        padding = ("",) * width
        for cells in body:
            self._add_row(rows, (cells + padding)[:width], name)
        return self._dataset(page, name, DatasetKind.TABLE, columns, rows)

    def _column_names(self, header: tuple[str, ...], width: int) -> tuple[str, ...]:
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
