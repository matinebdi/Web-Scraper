from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING, Final

from selenium.common.exceptions import (
    InvalidSessionIdException,
    NoSuchWindowException,
    WebDriverException,
)
from urllib3.exceptions import HTTPError

from scrapelab.core.errors import BrowserError, ExtractionError
from scrapelab.core.extractors.selector_extractor import SelectorExtractor
from scrapelab.core.limits import MAX_PICK_FIELDS, MAX_PICK_SELECTOR_CHARS
from scrapelab.core.models import PAGE_URL_COLUMN, FieldSpec, PickedPart
from scrapelab.core.pick.pick_script import (
    ARM_SCRIPT,
    PICK_BANNER_TEXT,
    PICK_STATE_KEY,
    POLL_SCRIPT,
)

if TYPE_CHECKING:
    from selenium.webdriver.remote.webdriver import WebDriver

# The answer holds one item selector and at most MAX_PICK_FIELDS fields of three short
# strings each; anything longer than this did not come from the picking script.
MAX_PICK_ANSWER_CHARS: Final[int] = (MAX_PICK_FIELDS + 1) * 3 * MAX_PICK_SELECTOR_CHARS
MAX_FIELD_NAME_CHARS: Final[int] = 40
MAX_ATTRIBUTE_CHARS: Final[int] = 40
# Far more parts than any page shows; a larger count is not believed.
MAX_MATCH_COUNT: Final[int] = 10_000_000
FIELD_NAME: Final[re.Pattern[str]] = re.compile(r"[a-z][a-z0-9_]*")
ATTRIBUTE_NAME: Final[re.Pattern[str]] = re.compile(r"[A-Za-z_:][A-Za-z0-9_:.-]*")
WINDOW_GONE_ERRORS: Final[tuple[type[Exception], ...]] = (
    NoSuchWindowException,
    InvalidSessionIdException,
)
DRIVER_ERRORS: Final[tuple[type[Exception], ...]] = (WebDriverException, HTTPError, OSError)
WINDOW_CLOSED_MESSAGE: Final[str] = "the Chrome window was closed"
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class ElementPicker:
    """Lets the user pick a part of a page that Chrome shows, and reads back what was clicked.

    ``arm`` sends ``ARM_SCRIPT`` (see ``pick_script.py``): a banner asks the user to click,
    the element under the pointer is outlined, and a click is taken by the script instead
    of the page, so no link is followed and no button pressed. The script works out the
    item selector and the default fields and leaves them on the page; ``poll`` reads them.

    Everything read back comes from the page and is not trusted. The answer must be JSON
    text of at most ``MAX_PICK_ANSWER_CHARS`` characters holding a selector of at most
    ``MAX_PICK_SELECTOR_CHARS`` characters that ``SelectorExtractor`` accepts and a match
    count of at least 1; otherwise it is dropped, written to Python's ``logging`` (logger
    ``scrapelab.core.pick.element_picker``), and the page is armed again so the user can
    click once more. Fields are checked one by one: at most ``MAX_PICK_FIELDS`` are kept,
    each with a unique lower-case snake_case name (never ``page_url``), a selector of at
    most ``MAX_PICK_SELECTOR_CHARS`` characters that ``SelectorExtractor`` accepts inside
    the item, and an empty or plain attribute name. A field that fails is dropped and
    logged, and the others are kept.
    """

    def arm(self, driver: WebDriver, page_url: str) -> None:
        """Start picking on the loaded page.

        Arming a page that is already waiting for a click changes nothing; arming a page
        that holds an answer starts picking anew.

        Args:
            driver: The browser showing the page.
            page_url: Address of the page, for error messages.

        Raises:
            BrowserError: If the script cannot be sent, as when the window was closed.
        """
        limits = (MAX_PICK_FIELDS, MAX_PICK_SELECTOR_CHARS)
        self._run(driver, page_url, ARM_SCRIPT, *limits, PICK_STATE_KEY, PICK_BANNER_TEXT)

    def poll(self, driver: WebDriver, page_url: str) -> PickedPart | None:
        """The part the user clicked, or None while they have not.

        A page that no longer holds the picking script, because it was reloaded or left,
        is armed again. An answer that fails the checks is dropped and the page armed
        again, so None is returned then too.

        Args:
            driver: The browser showing the page.
            page_url: Address of the page the browser shows, accepted by the caller; it
                becomes the picked part's ``page_url``.

        Returns:
            The checked part, or None.

        Raises:
            BrowserError: If the browser does not answer, as when the window was closed.
        """
        reply = self._run(driver, page_url, POLL_SCRIPT, MAX_PICK_ANSWER_CHARS, PICK_STATE_KEY)
        if not isinstance(reply, dict):
            self.arm(driver, page_url)
            return None
        text = reply.get("answer")
        if text is None:
            return None
        part = self._part(text, page_url)
        if part is None:
            self.arm(driver, page_url)
        return part

    def _part(self, text: object, page_url: str) -> PickedPart | None:
        """Turn the page's answer into a checked part, or None when it cannot be used."""
        if not isinstance(text, str) or not text or len(text) > MAX_PICK_ANSWER_CHARS:
            LOGGER.warning("dropped a pick answer from %s: no usable JSON text", page_url)
            return None
        try:
            answer = json.loads(text)
        except ValueError:
            LOGGER.warning("dropped a pick answer from %s: it is not JSON", page_url)
            return None
        if not isinstance(answer, dict):
            LOGGER.warning("dropped a pick answer from %s: it is not an object", page_url)
            return None
        selector = self._item_selector(answer.get("selector"), page_url)
        count = self._count(answer.get("count"))
        if selector is None or count is None:
            LOGGER.warning("dropped a pick answer from %s: no usable selector", page_url)
            return None
        fields = self._fields(answer.get("fields"), selector, page_url)
        return PickedPart(
            page_url=page_url, item_selector=selector, fields=fields, match_count=count
        )

    def _count(self, count: object) -> int | None:
        """The page's match count when it is a whole number from 1 to ``MAX_MATCH_COUNT``."""
        if isinstance(count, bool) or not isinstance(count, int):
            return None
        return count if 1 <= count <= MAX_MATCH_COUNT else None

    def _item_selector(self, selector: object, page_url: str) -> str | None:
        """The item selector when it is short, not blank and accepted, otherwise None."""
        if not isinstance(selector, str):
            return None
        trimmed = selector.strip()
        if not trimmed or len(trimmed) > MAX_PICK_SELECTOR_CHARS:
            return None
        try:
            SelectorExtractor(trimmed, ())
        except (ExtractionError, ValueError) as error:
            LOGGER.warning("the item selector picked on %s is refused: %s", page_url, error)
            return None
        return trimmed

    def _fields(self, raw: object, item_selector: str, page_url: str) -> tuple[FieldSpec, ...]:
        """The fields of the answer that pass every check, at most ``MAX_PICK_FIELDS``."""
        if not isinstance(raw, list):
            LOGGER.warning("the fields picked on %s are not a list; none are kept", page_url)
            return ()
        if len(raw) > MAX_PICK_FIELDS:
            message = "only the first %d of the %d fields picked on %s are kept"
            LOGGER.warning(message, MAX_PICK_FIELDS, len(raw), page_url)
        fields: list[FieldSpec] = []
        for entry in raw[:MAX_PICK_FIELDS]:
            field = self._field(entry, item_selector, page_url)
            if field is not None and all(field.name != kept.name for kept in fields):
                fields.append(field)
        return tuple(fields)

    def _field(self, entry: object, item_selector: str, page_url: str) -> FieldSpec | None:
        """One field of the answer when it passes every check, otherwise None, logged."""
        if not isinstance(entry, dict):
            LOGGER.warning("dropped a field picked on %s: it is not an object", page_url)
            return None
        name, selector, attribute = (entry.get(key) for key in ("name", "selector", "attribute"))
        if not (isinstance(name, str) and isinstance(selector, str) and isinstance(attribute, str)):
            LOGGER.warning("dropped a field picked on %s: it is not three strings", page_url)
            return None
        usable_name = len(name) <= MAX_FIELD_NAME_CHARS and FIELD_NAME.fullmatch(name)
        usable_attribute = not attribute or (
            len(attribute) <= MAX_ATTRIBUTE_CHARS and ATTRIBUTE_NAME.fullmatch(attribute)
        )
        short = 0 < len(selector.strip()) <= MAX_PICK_SELECTOR_CHARS
        if not (usable_name and usable_attribute and short) or name == PAGE_URL_COLUMN:
            shown = name[:MAX_FIELD_NAME_CHARS]
            LOGGER.warning("dropped the field %r picked on %s: not usable", shown, page_url)
            return None
        field = FieldSpec(name=name, selector=selector.strip(), attribute=attribute)
        try:
            SelectorExtractor(item_selector, (field,))
        except (ExtractionError, ValueError) as error:
            LOGGER.warning("dropped the field %r picked on %s: %s", name, page_url, error)
            return None
        return field

    def _run(self, driver: WebDriver, page_url: str, script: str, *args: object) -> object:
        """Run one of the picking scripts and return its answer.

        Raises:
            BrowserError: If the browser fails or cannot be reached; its message says
                ``WINDOW_CLOSED_MESSAGE`` when the window or the session is gone.
        """
        try:
            return driver.execute_script(script, *args)
        except WINDOW_GONE_ERRORS as error:
            raise BrowserError(WINDOW_CLOSED_MESSAGE) from error
        except WebDriverException as error:
            raise BrowserError(f"Chrome failed while picking on {page_url}: {error.msg}") from error
        except DRIVER_ERRORS as error:
            message = "chromedriver did not answer or could not be reached while picking on"
            raise BrowserError(f"{message} {page_url}: {error}") from error
