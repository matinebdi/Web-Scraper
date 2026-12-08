from typing import Final

from cssselect.xpath import XPathExpr
from parsel.csstranslator import HTMLTranslator

# The [1] makes lxml stop at the nearest sibling; without it, lxml collects every sibling
# first, which is slower still than counting them.
NO_PRECEDING_SIBLING: Final[str] = "not(preceding-sibling::*[1])"
NO_FOLLOWING_SIBLING: Final[str] = "not(following-sibling::*[1])"
NO_PRECEDING_OF_TYPE: Final[str] = "not(preceding-sibling::{element}[1])"
NO_FOLLOWING_OF_TYPE: Final[str] = "not(following-sibling::{element}[1])"


class LinearTranslator(HTMLTranslator):
    """Translates CSS to XPath like parsel, with the first, last and only pseudo-classes linear.

    cssselect writes ``:first-child`` as ``count(preceding-sibling::*) = 0``, which makes
    lxml count every sibling before each candidate: an element with 20 000 children
    takes seconds, and one with 40 000 more than half a minute, for a selector of one
    step. The same test written as ``not(preceding-sibling::*[1])`` stops at the nearest
    sibling, so it costs one step per candidate (``not(preceding-sibling::*)`` would not:
    lxml collects all the siblings before ``not`` looks at them). ``:first-of-type`` and its
    relatives stop at the nearest sibling of the same name, so a group of siblings costs
    one walk through it in all. The answers are the same; only the work differs.

    ``:first-child``, ``:last-child``, ``:only-child``, ``:first-of-type``,
    ``:last-of-type`` and ``:only-of-type`` are rewritten; every other part of a
    selector, ``::text`` and ``::attr()`` included, is translated by parsel as before.
    ``:nth-child()`` and its relatives still count, which ``SelectorGuard`` bounds.
    """

    def xpath_first_child_pseudo(self, xpath: XPathExpr) -> XPathExpr:
        """Translate ``:first-child`` as "no element sibling before it".

        Args:
            xpath: The expression built so far for this part of the selector.

        Returns:
            The expression with the condition added.
        """
        return xpath.add_condition(NO_PRECEDING_SIBLING)

    def xpath_last_child_pseudo(self, xpath: XPathExpr) -> XPathExpr:
        """Translate ``:last-child`` as "no element sibling after it".

        Args:
            xpath: The expression built so far for this part of the selector.

        Returns:
            The expression with the condition added.
        """
        return xpath.add_condition(NO_FOLLOWING_SIBLING)

    def xpath_only_child_pseudo(self, xpath: XPathExpr) -> XPathExpr:
        """Translate ``:only-child`` as "no element sibling before or after it".

        Args:
            xpath: The expression built so far for this part of the selector.

        Returns:
            The expression with the condition added.
        """
        return xpath.add_condition(f"{NO_PRECEDING_SIBLING} and {NO_FOLLOWING_SIBLING}")

    def xpath_first_of_type_pseudo(self, xpath: XPathExpr) -> XPathExpr:
        """Translate ``:first-of-type`` as "no sibling of the same name before it".

        Args:
            xpath: The expression built so far for this part of the selector.

        Returns:
            The expression with the condition added.

        Raises:
            ExpressionError: If the part names no element (``*:first-of-type``), which
                cssselect does not support either.
        """
        self._check_of_type_element(xpath, "first-of-type")
        return xpath.add_condition(NO_PRECEDING_OF_TYPE.format(element=xpath.element))

    def xpath_last_of_type_pseudo(self, xpath: XPathExpr) -> XPathExpr:
        """Translate ``:last-of-type`` as "no sibling of the same name after it".

        Args:
            xpath: The expression built so far for this part of the selector.

        Returns:
            The expression with the condition added.

        Raises:
            ExpressionError: If the part names no element (``*:last-of-type``).
        """
        self._check_of_type_element(xpath, "last-of-type")
        return xpath.add_condition(NO_FOLLOWING_OF_TYPE.format(element=xpath.element))

    def xpath_only_of_type_pseudo(self, xpath: XPathExpr) -> XPathExpr:
        """Translate ``:only-of-type`` as "no sibling of the same name before or after it".

        Args:
            xpath: The expression built so far for this part of the selector.

        Returns:
            The expression with the condition added.

        Raises:
            ExpressionError: If the part names no element (``*:only-of-type``).
        """
        self._check_of_type_element(xpath, "only-of-type")
        before = NO_PRECEDING_OF_TYPE.format(element=xpath.element)
        after = NO_FOLLOWING_OF_TYPE.format(element=xpath.element)
        return xpath.add_condition(f"{before} and {after}")
