from abc import ABC, abstractmethod
from typing import Any, Final
from urllib.parse import urljoin, urlsplit

from parsel import Selector

from scrapelab.core.errors import DataLimitError, ExtractionError
from scrapelab.core.limits import MAX_RESPONSE_BYTES, MAX_ROWS_PER_DATASET
from scrapelab.core.models import PAGE_URL_COLUMN, Dataset, DatasetKind, FetchedPage

WEB_SCHEMES: Final[frozenset[str]] = frozenset({"http", "https"})
# A page within MAX_RESPONSE_BYTES characters has fewer elements than characters, so no
# element has that many ancestors; the bound only makes the end of the climb visible.
MAX_ANCESTOR_STEPS: Final[int] = MAX_RESPONSE_BYTES


class Extractor(ABC):
    """Base class for how one page is turned into datasets.

    Besides the contract, the base class holds the small steps every extractor shares:
    parsing the page, reading text, making links absolute, telling how deeply matched
    elements sit inside one another (and letting go of them cheaply afterwards), and
    building a dataset whose first column is ``page_url`` within ``MAX_ROWS_PER_DATASET``
    rows.
    """

    @abstractmethod
    def extract(self, page: FetchedPage) -> tuple[Dataset, ...]:
        """Turn one page into datasets.

        Args:
            page: The downloaded page; its ``url`` is used to make links absolute and fills
                the ``page_url`` column.

        Returns:
            Zero or more datasets; none when the page holds nothing of this kind.

        Raises:
            ExtractionError: If the page or a selector cannot be used.
            DataLimitError: If one dataset would hold more than ``MAX_ROWS_PER_DATASET``
                rows, or the page would give more than ``MAX_DATASETS`` datasets.
        """

    def _parse(self, page: FetchedPage) -> Selector:
        """Parse the page's HTML; broken markup is repaired the way lxml repairs it.

        Raises:
            ExtractionError: If the HTML cannot be parsed at all.
        """
        try:
            return Selector(text=page.html, type="html")
        except (ValueError, SyntaxError) as error:
            raise ExtractionError(f"the page {page.url} cannot be parsed: {error}") from error

    def _text(self, node: Selector) -> str:
        """Text of a node with runs of whitespace turned into single spaces.

        For an element this is all the text inside it; for a text or attribute node
        (from ``::text`` or ``::attr()``) it is the node's own value.
        """
        return " ".join(self._raw_text(node).split())

    def _raw_text(self, node: Selector) -> str:
        """Text of a node as the page has it, whitespace untouched; see ``_text``."""
        root = node.root
        if isinstance(root, str):
            return root
        if isinstance(root.tag, str):
            return self._raw_element_text(root)
        # Not an element, such as a comment: parsel gives it as written.
        return str(node.get())

    def _element_text(self, element: Any) -> str:
        """All the text inside an lxml element, whitespace runs turned into single spaces."""
        return " ".join(self._raw_element_text(element).split())

    def _raw_element_text(self, element: Any) -> str:
        """All the text inside an lxml element, as XPath's ``string()`` gives it.

        Text nodes are joined in document order without a separator; comments are left
        out. lxml reads it with one XPath compiled once, so no ``Selector`` is built.
        """
        return str(element.text_content())

    def _hold(self, nodes: list[Any], page_url: str) -> dict[Any, int]:
        """Climb from every node to the top of the page, holding each element passed.

        lxml frees the Python object of an element by climbing to the nearest ancestor that
        still has one; on a deeply nested page, dropping many matched elements whose
        ancestors have none takes their number times the depth. Holding every ancestor,
        then dropping everything deepest first with ``_release``, makes each drop one
        step. The climb from a node stops at the nearest element already climbed, so the
        work grows with the number of elements that hold any of the nodes, not with the
        nodes times their depth.

        Args:
            nodes: lxml elements behind parsel's ``Selector.root``, or the plain strings a
                text or attribute match has there, which are passed over.
            page_url: Address of the page, for the error message.

        Returns:
            For every element climbed, the given ones included, how many of the given
            nodes are among it and its ancestors; give it to ``_held_depth`` and ``_release``.

        Raises:
            DataLimitError: If an element has more than ``MAX_ANCESTOR_STEPS`` ancestors.
        """
        marked: set[Any] = {node for node in nodes if not isinstance(node, str)}
        held: dict[Any, int] = {}
        for node in marked:
            self._climb(node, marked, held, page_url)
        return held

    def _held_depth(self, node: Any, held: dict[Any, int]) -> int:
        """How many of the nodes given to ``_hold`` hold this one, itself counted.

        A node that no other holds has depth 1, one inside such a node depth 2, and so on;
        a plain string (a text or attribute match) has depth 1.
        """
        return 1 if isinstance(node, str) else held[node]

    def _release(self, nodes: list[Any], held: dict[Any, int]) -> None:
        """Empty ``nodes``, then drop the held elements deepest first; see ``_hold``.

        ``held`` lists every element after its ancestors, so taking the newest entry
        first drops each element while its parent is still held.
        """
        nodes.clear()
        for _ in range(len(held)):
            held.popitem()

    def _climb(
        self, element: Any, marked: set[Any], held: dict[Any, int], page_url: str
    ) -> None:
        """Hold an element and its ancestors, counting the marked ones among each.

        Args:
            element: The lxml element.
            marked: The elements counted.
            held: For every element climbed so far on this page, the number of marked
                elements among it and its ancestors; filled in by this method, each
                element after its ancestors.
            page_url: Address of the page, for the error message.

        Raises:
            DataLimitError: If the element has more than ``MAX_ANCESTOR_STEPS`` ancestors.
        """
        path: list[Any] = []
        node = element
        for _ in range(MAX_ANCESTOR_STEPS):
            if node is None or node in held:
                count = held.get(node, 0)
                for ancestor in reversed(path):
                    count += ancestor in marked
                    held[ancestor] = count
                return
            path.append(node)
            node = node.getparent()
        raise DataLimitError(f"an element on {page_url} is nested too deep to be read")

    def _join(self, page_url: str, link: str) -> str:
        """Join a link to the page it was found on; a malformed link is kept as written."""
        trimmed = link.strip()
        try:
            return urljoin(page_url, trimmed)
        except ValueError:
            # A link Python cannot parse is still data; show it as the page wrote it.
            return trimmed

    def _web_address(self, page_url: str, link: str) -> str | None:
        """Absolute http or https address of a link, or None when the link is not one.

        Empty links and bare fragments point back at the page itself, and other schemes
        (``mailto:``, ``javascript:``, ``data:``) are not web pages, so all give None.
        """
        trimmed = link.strip()
        if not trimmed or trimmed.startswith("#"):
            return None
        joined = self._join(page_url, trimmed)
        try:
            parts = urlsplit(joined)
        except ValueError:
            # Kept as written by _join because it is malformed: not a usable address.
            return None
        if parts.scheme.lower() not in WEB_SCHEMES or not parts.netloc:
            return None
        return joined

    def _add_row(self, rows: list[tuple[str, ...]], row: tuple[str, ...], name: str) -> None:
        """Append one row, refusing to grow past ``MAX_ROWS_PER_DATASET``.

        Raises:
            DataLimitError: If ``rows`` already holds ``MAX_ROWS_PER_DATASET`` rows.
        """
        if len(rows) >= MAX_ROWS_PER_DATASET:
            message = f"dataset {name!r} has more than {MAX_ROWS_PER_DATASET} rows on one page"
            raise DataLimitError(message)
        rows.append(row)

    def _dataset(
        self,
        page: FetchedPage,
        name: str,
        kind: DatasetKind,
        columns: tuple[str, ...],
        rows: list[tuple[str, ...]],
    ) -> Dataset:
        """Build a dataset with ``page_url`` put in front of the columns and of every row."""
        prefixed = tuple((page.url, *row) for row in rows)
        return Dataset(name, kind, (PAGE_URL_COLUMN, *columns), prefixed)
