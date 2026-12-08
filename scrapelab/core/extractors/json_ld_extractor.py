import json
import logging
from itertools import islice
from typing import Any, Final

from parsel import Selector

from scrapelab.core.extractors.extractor import Extractor
from scrapelab.core.limits import MAX_JSON_LD_BLOCKS, MAX_JSON_LD_NODES
from scrapelab.core.models import Dataset, DatasetKind, FetchedPage

JSON_LD_DATASET_NAME: Final[str] = "JSON-LD"
JSON_LD_COLUMNS: Final[tuple[str, ...]] = ("block", "path", "value")
JSON_LD_MEDIA_TYPE: Final[str] = "application/ld+json"
SCRIPT_XPATH: Final[str] = "//script[@type]"
ROOT_PATH: Final[str] = ""
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class JsonLdExtractor(Extractor):
    """Flattens the JSON-LD blocks of a page into rows of block, path and value.

    Every ``<script type="application/ld+json">`` is a block, numbered from 1 in document
    order. Each leaf value of a block becomes one row: ``path`` names it with dotted keys
    and indexes in brackets (``offers.price``, ``image[0]``, ``review[1].author.name``;
    a block that is a bare value has the empty path), and ``value`` is the value as text
    (strings as written, numbers as JSON writes them, ``true``/``false``, and an empty
    cell for ``null``). Empty objects and lists have no leaves and give no row.

    The walk uses an explicit stack, never recursion, and visits at most
    ``MAX_JSON_LD_NODES`` values (objects, lists and leaves) per page. When a page holds
    more, the rows found so far are kept and the rest is skipped with a logged warning.
    A block that is not valid JSON, or nests deeper than the JSON parser accepts, is
    skipped with a logged warning; its number is not reused, and the other blocks still
    count. Only the first ``MAX_JSON_LD_BLOCKS`` blocks of a page are read, valid or not;
    when a page has more, the rest is skipped with a logged warning.
    """

    def extract(self, page: FetchedPage) -> tuple[Dataset, ...]:
        """Flatten the JSON-LD blocks of one page.

        Args:
            page: The downloaded page.

        Returns:
            One dataset named ``JSON-LD`` with columns ``page_url``, ``block``, ``path`` and
            ``value``, or no dataset when the page has no valid block with a leaf value.

        Raises:
            ExtractionError: If the page cannot be parsed.
        """
        rows: list[tuple[str, ...]] = []
        budget = MAX_JSON_LD_NODES
        for number, text in enumerate(self._blocks(self._parse(page), page.url), start=1):
            for data in self._load(text, number, page.url):
                leaves, visited, truncated = self._leaves(data, budget)
                budget -= visited
                for path, value in leaves:
                    self._add_row(rows, (str(number), path, value), JSON_LD_DATASET_NAME)
                if truncated:
                    message = "JSON-LD on %s holds more than %d values; the rest is skipped"
                    LOGGER.warning(message, page.url, MAX_JSON_LD_NODES)
                    return self._result(page, rows)
        return self._result(page, rows)

    def _result(self, page: FetchedPage, rows: list[tuple[str, ...]]) -> tuple[Dataset, ...]:
        """The dataset holding the rows, or nothing when there are none."""
        if not rows:
            return ()
        name, kind = JSON_LD_DATASET_NAME, DatasetKind.JSON_LD
        return (self._dataset(page, name, kind, JSON_LD_COLUMNS, rows),)

    def _blocks(self, document: Selector, page_url: str) -> tuple[str, ...]:
        """The text of the first ``MAX_JSON_LD_BLOCKS`` JSON-LD scripts, in document order.

        The ``type`` is compared without regard to case or surrounding whitespace, and a
        parameter such as ``; charset=utf-8`` is ignored. When the page has more blocks,
        a warning says the rest is skipped.
        """
        # lxml elements, not parsel Selectors: a page may hold a million scripts to look at.
        scripts: list[Any] = document.root.xpath(SCRIPT_XPATH)
        held = self._hold(scripts, page_url)
        try:
            return self._block_texts(scripts, page_url)
        finally:
            self._release(scripts, held)

    def _block_texts(self, scripts: list[Any], page_url: str) -> tuple[str, ...]:
        """The text of the first ``MAX_JSON_LD_BLOCKS`` scripts whose type is JSON-LD."""
        blocks: list[str] = []
        for script in scripts:
            media_type = script.get("type", "").split(";")[0].strip().lower()
            if media_type != JSON_LD_MEDIA_TYPE:
                continue
            if len(blocks) == MAX_JSON_LD_BLOCKS:
                message = "%s has more than %d JSON-LD blocks; the rest is skipped"
                LOGGER.warning(message, page_url, MAX_JSON_LD_BLOCKS)
                break
            blocks.append(self._raw_element_text(script))
        return tuple(blocks)

    def _load(self, text: str, number: int, page_url: str) -> tuple[object, ...]:
        """Parse one block: its value alone, or nothing when it is not usable JSON.

        A tuple is returned because ``null`` is a valid block and parses to None.
        """
        try:
            return (json.loads(text),)
        except (ValueError, RecursionError) as error:
            message = "skipped JSON-LD block %d on %s: not valid JSON (%s)"
            LOGGER.warning(message, number, page_url, type(error).__name__)
            return ()

    def _leaves(self, data: object, budget: int) -> tuple[list[tuple[str, str]], int, bool]:
        """Walk one parsed block depth-first in source order, visiting at most ``budget`` values.

        Args:
            data: The parsed block.
            budget: Most values (objects, lists and leaves) that may be visited.

        Returns:
            The path and text of each leaf visited, the number of values visited, and
            whether values were left unvisited because the budget ran out.
        """
        leaves: list[tuple[str, str]] = []
        stack: list[tuple[str, object]] = [(ROOT_PATH, data)]
        for visited in range(budget):
            if not stack:
                return leaves, visited, False
            path, value = stack.pop()
            if isinstance(value, dict | list):
                room = budget - visited - 1
                stack.extend(reversed(self._children(path, value, room + 1)))
                # Only the top ``room`` entries can still be visited; one more is kept so
                # that a non-empty stack at the end means the budget ran out.
                del stack[: max(0, len(stack) - room - 1)]
            else:
                leaves.append((path, self._cell(value)))
        return leaves, budget, bool(stack)

    def _children(
        self, path: str, value: dict[str, object] | list[object], limit: int
    ) -> list[tuple[str, object]]:
        """The first ``limit`` members of an object or list, each with its path."""
        if isinstance(value, dict):
            return [
                (f"{path}.{key}" if path else str(key), child)
                for key, child in islice(value.items(), limit)
            ]
        return [(f"{path}[{index}]", child) for index, child in enumerate(islice(value, limit))]

    def _cell(self, value: object) -> str:
        """A leaf value as the text of one cell."""
        if value is None:
            return ""
        if isinstance(value, str):
            return value
        if isinstance(value, bool):
            return "true" if value else "false"
        return json.dumps(value)
