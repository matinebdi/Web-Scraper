from typing import Any, Final

from cssselect import SelectorError, parse
from cssselect.parser import (
    Attrib,
    Class,
    CombinedSelector,
    Function,
    Hash,
    Matching,
    Negation,
    Pseudo,
    Relation,
    SpecificityAdjustment,
)
from parsel import Selector

from scrapelab.core.errors import DataLimitError, ExtractionError
from scrapelab.core.limits import MAX_SELECTOR_DEPTH, MAX_SELECTOR_SIBLINGS

CHILD_COMBINATOR: Final[str] = ">"
COUNTING_FUNCTIONS: Final[frozenset[str]] = frozenset(
    {"nth-child", "nth-last-child", "nth-of-type", "nth-last-of-type"}
)
# Child steps only, so lxml walks each level once: true when an element is nested more
# than MAX_SELECTOR_DEPTH levels deep, the html element being level 1.
DEEPER_XPATH: Final[str] = "boolean(/" + "/".join(["*"] * (MAX_SELECTOR_DEPTH + 1)) + ")"
WIDER_XPATH: Final[str] = f"boolean(//*[count(*) > {MAX_SELECTOR_SIBLINGS}])"
TREE_PARTS_PER_CHARACTER: Final[int] = 2
# Parts of a parse tree that wrap the part of the selector written before them.
WRAPPING_PARTS: Final[tuple[type, ...]] = (
    Attrib,
    Class,
    CombinedSelector,
    Function,
    Hash,
    Matching,
    Negation,
    Pseudo,
    Relation,
    SpecificityAdjustment,
)


class SelectorGuard:
    """Refuses a page before lxml reads it with a selector that would take it too long.

    lxml evaluates a CSS selector as XPath inside one call that Stop cannot interrupt,
    and some selectors cost far more than the size of the page on some pages. Two cases
    are bounded here, from cheap measurements taken in lxml itself before any selector
    is evaluated:

    - A selector of several steps joined by a descendant (`` ``), ``+`` or ``~``
      combinator, also inside ``:has()`` or ``:not()``, makes lxml go over the page
      once per element the earlier step matched; on deeply nested elements that work
      grows with the cube of the depth (a 44 KB page of ``div`` elements 4 000 deep took
      21 s for ``div div``). Such a selector is refused on a page that nests elements
      more than ``MAX_SELECTOR_DEPTH`` levels deep. Child steps (``>``) alone go over
      each element once and are never refused.
    - ``:nth-child()``, ``:nth-last-child()``, ``:nth-of-type()`` and
      ``:nth-last-of-type()`` count the siblings of every candidate, so a parent with n
      children costs n squared. Such a selector is refused on a page where an element
      has more than ``MAX_SELECTOR_SIBLINGS`` child elements. ``:first-child`` and the
      other first, last and only pseudo-classes do not count (``LinearTranslator``).

    Measuring takes one or two passes over the page in lxml, and none for a selector of
    one step without counting. The guard does not bound everything: a selector joined
    by `` ``, ``+`` or ``~`` over a large page whose earlier step matches many thousands
    of elements still makes lxml compare each new match with all found before, which
    grows with the square of the matches (80 000 ``div span`` pairs take about 20 s).
    """

    def __init__(self, selectors: tuple[tuple[str, str], ...]) -> None:
        """Note which of the selectors need which measurement.

        Args:
            selectors: Pairs of what a selector is for, as the error message names it
                (``"item selector"``), and the selector as the user typed it. Every
                selector must be valid CSS.

        Raises:
            ExtractionError: If a selector is not valid CSS.
        """
        self._stepped: Final[tuple[tuple[str, str], ...]] = tuple(
            (role, css) for role, css in selectors if self._has_steps(role, css)
        )
        self._counting: Final[tuple[tuple[str, str], ...]] = tuple(
            (role, css) for role, css in selectors if self._counts_siblings(role, css)
        )

    def check(self, document: Selector, page_url: str) -> None:
        """Refuse a page one of the selectors would take too long on.

        Args:
            document: The parsed page.
            page_url: Address of the page, for the error message.

        Raises:
            DataLimitError: If a selector of several steps meets a page nested more than
                ``MAX_SELECTOR_DEPTH`` levels deep, or a counting selector a page where
                an element has more than ``MAX_SELECTOR_SIBLINGS`` children.
        """
        if self._stepped and document.xpath(DEEPER_XPATH).get() == "1":
            role, css = self._stepped[0]
            message = (
                f"{page_url} nests its elements more than {MAX_SELECTOR_DEPTH} levels deep, "
                f"too deeply for the {role} {css!r} to be read safely: a selector of more "
                "than one step is only used on pages nested at most "
                f"{MAX_SELECTOR_DEPTH} levels deep, unless its steps are joined by '>' only"
            )
            raise DataLimitError(message)
        if self._counting and document.xpath(WIDER_XPATH).get() == "1":
            role, css = self._counting[0]
            message = (
                f"{page_url} has an element with more than {MAX_SELECTOR_SIBLINGS} "
                f"elements directly inside it, too many for the {role} {css!r} to be read "
                "safely: :nth-child() and its relatives are only used on pages where no "
                f"element holds more than {MAX_SELECTOR_SIBLINGS}"
            )
            raise DataLimitError(message)

    def _has_steps(self, role: str, css: str) -> bool:
        """Whether a selector joins steps with a combinator other than ``>``."""
        return any(
            isinstance(part, CombinedSelector) and part.combinator != CHILD_COMBINATOR
            for part in self._parts(role, css)
        )

    def _counts_siblings(self, role: str, css: str) -> bool:
        """Whether a selector uses ``:nth-child()`` or one of its relatives."""
        return any(
            isinstance(part, Function) and part.name.lower() in COUNTING_FUNCTIONS
            for part in self._parts(role, css)
        )

    def _parts(self, role: str, css: str) -> list[Any]:
        """Every part of a selector's parse tree, found without recursion.

        The arguments of ``:has()``, ``:not()``, ``:is()`` and ``:where()`` are parts too.

        Raises:
            ExtractionError: If the selector is not valid CSS.
        """
        try:
            pending: list[Any] = [selector.parsed_tree for selector in parse(css.strip())]
        except SelectorError as error:
            raise ExtractionError(f"the {role} {css!r} is not valid CSS: {error}") from error
        found: list[Any] = []
        # Every part of the tree comes from at least one character of the selector.
        for _ in range(TREE_PARTS_PER_CHARACTER * len(css) + 2):
            if not pending:
                return found
            part = pending.pop()
            found.append(part)
            pending.extend(self._inner(part))
        raise AssertionError(f"the {role} {css!r} has more parts than characters")

    def _inner(self, part: Any) -> list[Any]:
        """The parts directly inside one part of a parse tree."""
        inner: list[Any] = []
        if isinstance(part, CombinedSelector | Negation):
            inner.append(part.subselector)
        if isinstance(part, Relation):
            inner.extend(argument.parsed_tree for _, argument in part.arguments)
        if isinstance(part, Matching | SpecificityAdjustment):
            inner.extend(part.selector_list)
        if isinstance(part, WRAPPING_PARTS):
            wrapping: Any = part
            inner.append(wrapping.selector)
        return inner
