from typing import Final

from cssselect import SelectorError
from parsel import Selector, css2xpath

from scrapelab.core.errors import ExtractionError
from scrapelab.core.extractors.extractor import Extractor
from scrapelab.core.limits import MAX_FIELDS
from scrapelab.core.models import PAGE_URL_COLUMN, Dataset, DatasetKind, FetchedPage, FieldSpec

RECORDS_DATASET_NAME: Final[str] = "Records"
LINK_ATTRIBUTES: Final[frozenset[str]] = frozenset({"href", "src"})
PROBE_HTML: Final[str] = "<html><body></body></html>"
ELEMENT_XPATH: Final[str] = "self::*"


class SelectorExtractor(Extractor):
    """Builds one record per item the user's item selector matches, with one cell per field.

    Each field's selector is applied inside the item, and the first match gives the cell:
    its text with whitespace runs turned into single spaces when the field names no
    attribute, otherwise the value of that attribute (``href`` and ``src`` made absolute
    against the page address). A field that matches nothing in an item, or whose element
    lacks the attribute, gives an empty cell. Parsel's ``::text`` and ``::attr(name)``
    may be used in a selector.

    Every selector is checked when the extractor is created, so a mistake is reported
    before the crawl starts, never in the middle of it. A field named ``page_url`` is
    refused for the same reason: that column always holds the page address.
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
        self._item_xpath: Final[str] = self._compile(item_selector, "item selector")
        self._field_xpaths: Final[tuple[str, ...]] = tuple(
            self._compile(field.selector, f"selector of field {field.name!r}") for field in fields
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
            DataLimitError: If the item selector matches more than
                ``MAX_ROWS_PER_DATASET`` items.
        """
        rows: list[tuple[str, ...]] = []
        for item in self._parse(page).xpath(self._item_xpath):
            self._add_row(rows, self._record(item, page.url), RECORDS_DATASET_NAME)
        if not rows:
            return ()
        columns = tuple(field.name for field in self._fields)
        return (self._dataset(page, RECORDS_DATASET_NAME, DatasetKind.RECORDS, columns, rows),)

    def _record(self, item: Selector, page_url: str) -> tuple[str, ...]:
        """The cells of one item, one per field."""
        cells: list[str] = []
        for field, xpath in zip(self._fields, self._field_xpaths, strict=True):
            matches = item.xpath(xpath)
            cells.append(self._cell(matches[0], field, page_url) if matches else "")
        return tuple(cells)

    def _cell(self, node: Selector, field: FieldSpec, page_url: str) -> str:
        """The value one field reads from its first match."""
        attribute = field.attribute.strip()
        if not attribute:
            return self._text(node)
        if not node.xpath(ELEMENT_XPATH):
            # A text or attribute node (``::text``, ``::attr()``) has no attributes.
            return ""
        value = node.attrib.get(attribute, "").strip()
        if value and attribute.lower() in LINK_ATTRIBUTES:
            return self._join(page_url, value)
        return value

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
            xpath = css2xpath(css.strip())
            Selector(text=PROBE_HTML, type="html").xpath(xpath)
        except (SelectorError, ValueError) as error:
            raise ExtractionError(f"the {role} {css!r} is not valid CSS: {error}") from error
        return xpath
