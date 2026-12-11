import logging
from typing import Any, Final

from cssselect import SelectorError, parse
from cssselect.parser import CombinedSelector
from parsel import Selector

from scrapelab.core.errors import DataLimitError, ExtractionError
from scrapelab.core.extractors.extractor import Extractor
from scrapelab.core.extractors.image_address import ImageAddress
from scrapelab.core.extractors.linear_translator import LinearTranslator
from scrapelab.core.extractors.selector_guard import SelectorGuard
from scrapelab.core.limits import (
    MAX_FIELDS,
    MAX_ITEM_DEPTH,
    MAX_NESTED_ITEM_NODES,
    MAX_RECORD_TEXT_CHARS,
    MAX_ROWS_PER_DATASET,
)
from scrapelab.core.models import PAGE_URL_COLUMN, Dataset, DatasetKind, FetchedPage, FieldSpec

RECORDS_DATASET_NAME: Final[str] = "Records"
LINK_ATTRIBUTES: Final[frozenset[str]] = frozenset({"href", "src"})
IMAGE_ATTRIBUTE: Final[str] = "src"
IMAGE_TAG: Final[str] = "img"
PROBE_HTML: Final[str] = "<html><body></body></html>"
ELEMENT_XPATH: Final[str] = "self::*"
# One item more than a dataset may hold is enough to know the page has too many.
ITEMS_TO_READ_XPATH: Final[str] = "({xpath})[position() <= " + f"{MAX_ROWS_PER_DATASET + 1}]"
# A selector of one step (no combinator, no ``::`` part, no comma) becomes one XPath step,
# and a ``[1]`` on that step lets lxml stop at the first match instead of finding them all.
FIRST_OF_STEP_XPATH: Final[str] = "{xpath}[1]"
FIRST_OF_PATH_XPATH: Final[str] = "({xpath})[1]"
NODE_COUNT_XPATH: Final[str] = "count(descendant-or-self::node())"
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class SelectorExtractor(Extractor):
    """Builds one record per item the user's item selector matches, with one cell per field.

    Each field's selector is applied inside the item, and the first match gives the cell:
    its text with whitespace runs turned into single spaces when the field names no
    attribute, otherwise the value of that attribute (``href`` and ``src`` made absolute
    against the page address). A field that matches nothing in an item, or whose element
    lacks the attribute, gives an empty cell. Parsel's ``::text`` and ``::attr(name)``
    may be used in a selector. Only the first match of a field is built; the others are
    never turned into Python objects. The selector ``:scope`` matches the item itself, so
    a field can read the item's whole text or an attribute of the item element.

    A field that reads ``src`` from an ``<img>`` gets the address an ``ImageAddress``
    finds (lazy-loading attributes, ``src``, ``srcset``, the ``<source>`` of its
    ``<picture>``), so a picture whose ``src`` a script fills in later still gives its
    address; when it finds none, the ``src`` as written is read as for any attribute.

    Every selector is checked when the extractor is created, so a mistake is reported
    before the crawl starts, never in the middle of it. A field named ``page_url`` is
    refused for the same reason: that column always holds the page address.

    The work is bounded, so a small hostile page cannot keep the extractor busy. A page
    whose item selector matches more than ``MAX_ROWS_PER_DATASET`` items, nested ones
    included, is refused with ``DataLimitError`` before any item is read. An item inside
    other items is read like any other, since nested lists and comment threads are real
    data, but one nested more than ``MAX_ITEM_DEPTH`` items deep is not: each item around
    it searches the same part of the page again. It gives no record, and a warning naming
    how many were skipped goes to Python's ``logging`` (logger
    ``scrapelab.core.extractors.selector_extractor``). Before the fields of a nested item
    are read, its nodes are counted once per field; reading stops with ``DataLimitError``
    once that count passes ``MAX_NESTED_ITEM_NODES`` for the page, or once the cells of a
    page have read more than ``MAX_RECORD_TEXT_CHARS`` characters of text and attribute
    values. Items, and the elements around them, are let go of deepest first (see
    ``Extractor._hold``).

    Before any selector is evaluated, a ``SelectorGuard`` refuses with ``DataLimitError``
    a page that the item selector or a field selector would take lxml too long on: a
    page nested more than ``MAX_SELECTOR_DEPTH`` levels deep for a selector of several
    steps, or one with an element of more than ``MAX_SELECTOR_SIBLINGS`` children for
    ``:nth-child()`` and its relatives. A field selector is applied inside each item,
    but the page as a whole is measured. Selectors are translated by
    ``LinearTranslator``.
    """

    def __init__(self, item_selector: str, fields: tuple[FieldSpec, ...]) -> None:
        """Create an extractor for the user's selectors.

        Args:
            item_selector: CSS selector of one record.
            fields: The fields of each record, in column order; at most ``MAX_FIELDS``,
                with unique names. May be empty, which lists only where each item was found.

        Raises:
            ExtractionError: If a selector is not valid CSS or a field is named
                ``page_url``.
            ValueError: If there are more than ``MAX_FIELDS`` fields or two share a name.
        """
        if len(fields) > MAX_FIELDS:
            raise ValueError(f"at most {MAX_FIELDS} fields are allowed, got {len(fields)}")
        names = [field.name for field in fields]
        if len(set(names)) != len(names):
            raise ValueError(f"field names must be unique, got {names}")
        if PAGE_URL_COLUMN in names:
            message = f"a field may not be named {PAGE_URL_COLUMN!r}: it holds the page address"
            raise ExtractionError(message)
        self._fields: Final[tuple[FieldSpec, ...]] = fields
        self._image_address: Final[ImageAddress] = ImageAddress()
        self._translator: Final[LinearTranslator] = LinearTranslator()
        item_xpath = self._compile(item_selector, "item selector")
        self._items_xpath: Final[str] = ITEMS_TO_READ_XPATH.format(xpath=item_xpath)
        self._field_xpaths: Final[tuple[str, ...]] = tuple(
            self._first_match(
                field.selector, self._compile(field.selector, f"selector of field {field.name!r}")
            )
            for field in fields
        )
        roles = tuple((f"selector of field {field.name!r}", field.selector) for field in fields)
        self._guard: Final[SelectorGuard] = SelectorGuard(
            (("item selector", item_selector), *roles)
        )

    def extract(self, page: FetchedPage) -> tuple[Dataset, ...]:
        """Build the records of one page.

        Args:
            page: The downloaded page; ``href`` and ``src`` values are joined to its ``url``.

        Returns:
            One dataset named ``Records`` with ``page_url`` and then one column per field,
            or no dataset when the item selector matches nothing.

        Raises:
            ExtractionError: If the page cannot be parsed.
            DataLimitError: If the page is nested too deeply, or holds too many
                children in one element, for a selector to be read safely; nothing is
                evaluated then. Also if the item selector matches more than
                ``MAX_ROWS_PER_DATASET`` items, the fields of nested items would search
                more than ``MAX_NESTED_ITEM_NODES`` nodes, or the cells read more than
                ``MAX_RECORD_TEXT_CHARS`` characters.
        """
        document = self._parse(page)
        self._guard.check(document, page.url)
        items = document.xpath(self._items_xpath)
        found = len(items)
        roots: list[Any] = [item.root for item in items]
        held = self._hold(roots, page.url)
        try:
            if found > MAX_ROWS_PER_DATASET:
                message = f"the item selector matches more than {MAX_ROWS_PER_DATASET} items"
                raise DataLimitError(f"{message} on {page.url}, nested ones included")
            rows = self._records(items, held, page.url)
        finally:
            items.clear()
            self._release(roots, held)
        if found > len(rows):
            message = "skipped %d items on %s nested more than %d items deep"
            LOGGER.warning(message, found - len(rows), page.url, MAX_ITEM_DEPTH)
        if not rows:
            return ()
        columns = tuple(field.name for field in self._fields)
        return (self._dataset(page, RECORDS_DATASET_NAME, DatasetKind.RECORDS, columns, rows),)

    def _records(
        self, items: list[Selector], held: dict[Any, int], page_url: str
    ) -> list[tuple[str, ...]]:
        """One record per item nested at most ``MAX_ITEM_DEPTH`` items deep.

        Raises:
            DataLimitError: If the fields of nested items would search more than
                ``MAX_NESTED_ITEM_NODES`` nodes, or the cells read more than
                ``MAX_RECORD_TEXT_CHARS`` characters.
        """
        rows: list[tuple[str, ...]] = []
        chars_left = MAX_RECORD_TEXT_CHARS
        nodes_left = MAX_NESTED_ITEM_NODES
        for item in items:
            depth = self._held_depth(item.root, held)
            if depth > MAX_ITEM_DEPTH:
                continue
            if depth > 1:
                nodes_left = self._charge_nested(item, nodes_left, page_url)
            record, chars_left = self._record(item, page_url, chars_left)
            self._add_row(rows, record, RECORDS_DATASET_NAME)
        return rows

    def _charge_nested(self, item: Selector, nodes_left: int, page_url: str) -> int:
        """Count what the fields will search in an item inside another item.

        Items that hold no other item cover separate parts of the page, so their fields
        search each part once; a nested item makes its part be searched again, once per
        field. Its nodes are counted before its fields are read.

        Returns:
            How many nodes the fields of nested items may still search.

        Raises:
            DataLimitError: If the item's nodes times the number of fields is more than
                ``nodes_left``.
        """
        if not self._fields:
            return nodes_left
        nodes = round(float(item.xpath(NODE_COUNT_XPATH).get(default="0")))
        searched = nodes * len(self._fields)
        if searched > nodes_left:
            message = f"the fields of the items nested in other items on {page_url}"
            raise DataLimitError(f"{message} would search more than {MAX_NESTED_ITEM_NODES} nodes")
        return nodes_left - searched

    def _record(
        self, item: Selector, page_url: str, chars_left: int
    ) -> tuple[tuple[str, ...], int]:
        """The cells of one item, one per field, and how many characters may still be read.

        Raises:
            DataLimitError: If the cells read more than ``chars_left`` characters.
        """
        cells: list[str] = []
        for field, xpath in zip(self._fields, self._field_xpaths, strict=True):
            matches = item.xpath(xpath)
            cell, read = self._cell(matches[0], field, page_url) if matches else ("", 0)
            if read > chars_left:
                message = f"the records on {page_url} read more than {MAX_RECORD_TEXT_CHARS}"
                raise DataLimitError(f"{message} characters of text and attribute values")
            chars_left -= read
            cells.append(cell)
        return tuple(cells), chars_left

    def _cell(self, node: Selector, field: FieldSpec, page_url: str) -> tuple[str, int]:
        """The value one field reads from its first match, and how many characters were read."""
        attribute = field.attribute.strip()
        if not attribute:
            text = self._raw_text(node)
            return " ".join(text.split()), len(text)
        if not node.xpath(ELEMENT_XPATH):
            # A text or attribute node (``::text``, ``::attr()``) has no attributes.
            return "", 0
        if attribute.lower() == IMAGE_ATTRIBUTE and node.root.tag == IMAGE_TAG:
            address = self._image_address.of(page_url, node.root)
            if address is not None:
                return address, len(address)
        written = node.attrib.get(attribute, "")
        value = written.strip()
        if value and attribute.lower() in LINK_ATTRIBUTES:
            return self._join(page_url, value), len(written)
        return value, len(written)

    def _first_match(self, css: str, xpath: str) -> str:
        """An XPath that gives only the first node, in document order, ``xpath`` gives.

        Args:
            css: The selector as the user typed it, already known to be valid.
            xpath: Its translation by ``_compile``.

        Returns:
            ``xpath`` with ``[1]`` on its one step when the selector is one step, so
            lxml stops at the first match; otherwise the whole path wrapped and cut to
            its first node.
        """
        (first, *others) = parse(css.strip())
        if others or first.pseudo_element is not None:
            return FIRST_OF_PATH_XPATH.format(xpath=xpath)
        if isinstance(first.parsed_tree, CombinedSelector):
            return FIRST_OF_PATH_XPATH.format(xpath=xpath)
        return FIRST_OF_STEP_XPATH.format(xpath=xpath)

    def _compile(self, css: str, role: str) -> str:
        """Translate a CSS selector to XPath and try it once, so it cannot fail later.

        Args:
            css: The selector as the user typed it.
            role: What the selector is for, used in the error message.

        Returns:
            The equivalent XPath expression, relative to the node it is applied to.

        Raises:
            ExtractionError: If the selector is blank or not valid CSS.
        """
        try:
            xpath = self._translator.css_to_xpath(css.strip())
            Selector(text=PROBE_HTML, type="html").xpath(xpath)
        except (SelectorError, ValueError) as error:
            raise ExtractionError(f"the {role} {css!r} is not valid CSS: {error}") from error
        return xpath
