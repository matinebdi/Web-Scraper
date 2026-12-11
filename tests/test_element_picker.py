import json
import logging
from collections.abc import Iterator
from typing import Final

import pytest
from scrapelab.core.errors import BrowserError
from scrapelab.core.extractors.selector_extractor import SelectorExtractor
from scrapelab.core.limits import MAX_PICK_FIELDS, MAX_PICK_SELECTOR_CHARS
from scrapelab.core.models import FieldSpec, PickedPart
from scrapelab.core.pick.element_picker import MAX_PICK_ANSWER_CHARS, ElementPicker
from scrapelab.core.pick.pick_script import PICK_BANNER_TEXT, PICK_STATE_KEY
from scrapelab.core.sources.chrome_driver_factory import ChromeDriverFactory
from selenium.common.exceptions import NoSuchWindowException, WebDriverException
from selenium.webdriver.remote.webdriver import WebDriver

from tests.support.fake_pick_driver import FakePickDriver
from tests.support.sample_site import SampleSite
from tests.support.site_pages import SitePages

PAGE_URL: Final[str] = "https://shop.example/list.html"
PICKER_LOGGER: Final[str] = "scrapelab.core.pick.element_picker"
PAGES: Final[SitePages] = SitePages()
GOOD_FIELDS: Final[list[dict[str, str]]] = [
    {"name": "text", "selector": ":scope", "attribute": ""},
    {"name": "title", "selector": "h2", "attribute": ""},
    {"name": "link", "selector": "a", "attribute": "href"},
]
CLICK_SCRIPT: Final[str] = """
const target = document.querySelector(arguments[0]);
target.dispatchEvent(new MouseEvent("mousemove", {bubbles: true, cancelable: true}));
return target.dispatchEvent(new MouseEvent("click", {bubbles: true, cancelable: true}));
"""
BOOK_COUNT: Final[int] = 5
# How many of the elements a selector matches hold one book card each.
SAME_CARDS_SCRIPT: Final[str] = """
return Array.from(document.querySelectorAll(arguments[0]))
  .filter((element) => element.querySelectorAll("article.product_pod").length === 1
    || element.matches("article.product_pod")).length;
"""
MARKS_SCRIPT: Final[str] = """
return Array.from(document.body.querySelectorAll("div"))
  .filter((element) => element.textContent === arguments[0]).length;
"""


class PickAnswer:
    """Writes the JSON text the picking script leaves on the page, for scripted replies."""

    @staticmethod
    def text(selector: object = "article.card", count: object = 4, fields: object = None) -> str:
        """The answer as JSON text.

        Args:
            selector: The item selector.
            count: The match count.
            fields: The fields; ``GOOD_FIELDS`` when None.

        Returns:
            The answer as JSON text.
        """
        chosen = GOOD_FIELDS if fields is None else fields
        return json.dumps({"selector": selector, "count": count, "fields": chosen})


class TestElementPicker:
    """How ElementPicker arms a page and checks what it reads back, with a fake browser."""

    def test_arm_sends_the_script_with_its_limits(self) -> None:
        """Arming hands the limits, the state key and the banner text as data."""
        driver = FakePickDriver()
        ElementPicker().arm(driver, PAGE_URL)
        assert driver.arm_count == 1
        expected = (MAX_PICK_FIELDS, MAX_PICK_SELECTOR_CHARS, PICK_STATE_KEY, PICK_BANNER_TEXT)
        assert driver.script_arguments == (expected,)

    def test_waiting_page_gives_none(self) -> None:
        """While the user has not clicked, poll gives None and does not arm again."""
        driver = FakePickDriver(replies=({"waiting": True},))
        assert ElementPicker().poll(driver, PAGE_URL) is None
        assert driver.arm_count == 0
        assert driver.script_arguments == ((MAX_PICK_ANSWER_CHARS, PICK_STATE_KEY),)

    def test_good_answer_becomes_a_picked_part(self) -> None:
        """A well-formed answer is a part with the page address and every field."""
        driver = FakePickDriver(replies=({"answer": PickAnswer.text(" article.card ")},))
        part = ElementPicker().poll(driver, PAGE_URL)
        assert part == PickedPart(
            page_url=PAGE_URL,
            item_selector="article.card",
            fields=(
                FieldSpec("text", ":scope", ""),
                FieldSpec("title", "h2", ""),
                FieldSpec("link", "a", "href"),
            ),
            match_count=4,
        )
        assert driver.arm_count == 0

    def test_child_chain_selector_is_accepted(self) -> None:
        """The script's chain from a classed ancestor, ``>`` spaced, passes the checks."""
        selector = "article.product_pod > h3 > a"
        driver = FakePickDriver(replies=({"answer": PickAnswer.text(selector, 20)},))
        part = ElementPicker().poll(driver, PAGE_URL)
        assert part is not None
        assert (part.item_selector, part.match_count) == (selector, 20)

    def test_page_without_the_script_is_armed_again(self) -> None:
        """A reloaded page answers null; it is armed again and nothing is picked yet."""
        driver = FakePickDriver(replies=(None,))
        assert ElementPicker().poll(driver, PAGE_URL) is None
        assert driver.arm_count == 1

    @pytest.mark.parametrize(
        "reply",
        [
            {"answer": ""},
            {"answer": 42},
            {"answer": "not json"},
            {"answer": "[1, 2]"},
            {"answer": PickAnswer.text(selector="")},
            {"answer": PickAnswer.text(selector=7)},
            {"answer": PickAnswer.text(selector="article[")},
            {"answer": PickAnswer.text(selector="a" * (MAX_PICK_SELECTOR_CHARS + 1))},
            {"answer": PickAnswer.text(count=0)},
            {"answer": PickAnswer.text(count=True)},
            {"answer": PickAnswer.text(count="4")},
            {"answer": "x" * (MAX_PICK_ANSWER_CHARS + 1)},
        ],
        ids=[
            "empty",
            "not-text",
            "not-json",
            "not-object",
            "blank-selector",
            "number-selector",
            "invalid-css",
            "long-selector",
            "no-match",
            "bool-count",
            "text-count",
            "too-long",
        ],
    )
    def test_unusable_answer_is_dropped_logged_and_armed_again(
        self, reply: object, caplog: pytest.LogCaptureFixture
    ) -> None:
        """An answer without a usable item selector is never trusted; the user may retry."""
        driver = FakePickDriver(replies=(reply,))
        with caplog.at_level(logging.WARNING, logger=PICKER_LOGGER):
            assert ElementPicker().poll(driver, PAGE_URL) is None
        assert driver.arm_count == 1
        assert any("dropped a pick answer" in record.getMessage() for record in caplog.records)

    def test_bad_fields_are_dropped_and_the_others_kept(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Malformed and hostile fields go; good ones stay, in order, without repeats."""
        fields: list[object] = [
            {"name": "text", "selector": ":scope", "attribute": ""},
            "not an object",
            {"name": "Price", "selector": "span", "attribute": ""},
            {"name": "page_url", "selector": "a", "attribute": "href"},
            {"name": "evil", "selector": "span[", "attribute": ""},
            {"name": "attr", "selector": "a", "attribute": "on click"},
            {"name": "long", "selector": "b" * (MAX_PICK_SELECTOR_CHARS + 1), "attribute": ""},
            {"name": "number", "selector": 3, "attribute": ""},
            {"name": "text", "selector": "p", "attribute": ""},
            {"name": "price", "selector": "span.price", "attribute": ""},
        ]
        driver = FakePickDriver(replies=({"answer": PickAnswer.text(fields=fields)},))
        with caplog.at_level(logging.WARNING, logger=PICKER_LOGGER):
            part = ElementPicker().poll(driver, PAGE_URL)
        assert part is not None
        assert part.fields[:1] == (FieldSpec("text", ":scope", ""),)
        assert len(caplog.records) >= 7
        # Only the first MAX_PICK_FIELDS entries are looked at.
        assert len(fields) > MAX_PICK_FIELDS
        assert all(field.name in {"text", "price"} for field in part.fields)

    def test_fields_that_are_not_a_list_give_no_fields(self) -> None:
        """A part whose fields are malformed is still the part, with no fields."""
        driver = FakePickDriver(replies=({"answer": PickAnswer.text(fields={"name": "x"})},))
        part = ElementPicker().poll(driver, PAGE_URL)
        assert part is not None
        assert part.fields == ()

    def test_more_fields_than_allowed_are_cut(self) -> None:
        """At most ``MAX_PICK_FIELDS`` fields are kept, the first ones."""
        fields = [
            {"name": f"f{index}", "selector": "b", "attribute": ""}
            for index in range(MAX_PICK_FIELDS + 3)
        ]
        driver = FakePickDriver(replies=({"answer": PickAnswer.text(fields=fields)},))
        part = ElementPicker().poll(driver, PAGE_URL)
        assert part is not None
        assert [field.name for field in part.fields] == [
            f"f{index}" for index in range(MAX_PICK_FIELDS)
        ]

    @pytest.mark.parametrize(
        ("error", "message"),
        [
            (NoSuchWindowException("target window already closed"), "window was closed"),
            (WebDriverException("crashed"), "Chrome failed while picking"),
            (OSError("connection refused"), "chromedriver did not answer"),
        ],
        ids=["window-closed", "chrome-failed", "chromedriver-gone"],
    )
    def test_browser_failure_is_a_browser_error(self, error: Exception, message: str) -> None:
        """A failing browser raises BrowserError, saying so when the window was closed."""
        driver = FakePickDriver(replies=(error,))
        with pytest.raises(BrowserError, match=message):
            ElementPicker().poll(driver, PAGE_URL)


@pytest.fixture
def headless_driver() -> Iterator[WebDriver]:
    """A real Chrome, hidden, quit after the test.

    Yields:
        The running browser.
    """
    driver = ChromeDriverFactory(show_window=False).create()
    try:
        yield driver
    finally:
        driver.quit()


@pytest.mark.browser
class TestElementPickerInChrome:
    """The picking script itself, in a real headless Chrome on the sample site."""

    def test_clicking_a_card_title_picks_every_card(
        self, headless_driver: WebDriver, sample_site: SampleSite
    ) -> None:
        """The title's card is the item, matching all 4; the fields read sensible cells.

        The page is reloaded once after arming, so poll has to arm it again; the click
        then goes to a card's title. Armed once more, a click on a card's link picks the
        card as well and the link is not followed.
        """
        url = sample_site.url("/listing/page-1.html")
        headless_driver.get(url)
        picker = ElementPicker()
        picker.arm(headless_driver, url)
        headless_driver.refresh()
        assert picker.poll(headless_driver, url) is None
        assert headless_driver.execute_script(MARKS_SCRIPT, PICK_BANNER_TEXT) == 1
        not_cancelled = headless_driver.execute_script(CLICK_SCRIPT, "article.card h2.title")
        part = picker.poll(headless_driver, url)
        assert not_cancelled is False
        picker.arm(headless_driver, url)
        assert headless_driver.execute_script(CLICK_SCRIPT, "article.card a.more") is False
        assert picker.poll(headless_driver, url) == part
        assert headless_driver.current_url == url
        assert part is not None
        assert (part.item_selector, part.match_count) == ("article.card", 4)
        assert part.fields == (
            FieldSpec("text", ":scope", ""),
            FieldSpec("title", "h2", ""),
            FieldSpec("link", "a", "href"),
            FieldSpec("image", "img", "src"),
            FieldSpec("price", "span.price", ""),
        )
        assert headless_driver.execute_script(MARKS_SCRIPT, PICK_BANNER_TEXT) == 0
        (records,) = SelectorExtractor(part.item_selector, part.fields).extract(
            PAGES.page("listing/page-1.html")
        )
        assert len(records.rows) == 4
        assert records.rows[0][2:] == (
            "Oak Side Table",
            PAGES.url("listing/item-01.html"),
            PAGES.url("images/item.svg"),
            "€89.00",
        )
        self._check_classless_title(headless_driver, sample_site)

    def _check_classless_title(self, driver: WebDriver, sample_site: SampleSite) -> None:
        """A classless title link on a books.toscrape-shaped page picks every book card.

        The bare ``a`` repeats far more often than the cards, in the header and footer
        too, so the cards are found through the nearest ancestor with a class.

        Args:
            driver: The headless browser.
            sample_site: The running sample site.
        """
        url = sample_site.url("/pick/books.html")
        driver.get(url)
        picker = ElementPicker()
        picker.arm(driver, url)
        driver.execute_script(CLICK_SCRIPT, "article.product_pod h3 a")
        part = picker.poll(driver, url)
        assert part is not None
        assert part.match_count == BOOK_COUNT
        assert part.item_selector in {"li.col-xs-6.col-sm-4", "article.product_pod"}
        cards = driver.execute_script(SAME_CARDS_SCRIPT, part.item_selector)
        assert cards == BOOK_COUNT
        assert part.fields == (
            FieldSpec("text", ":scope", ""),
            FieldSpec("title", "h3", ""),
            FieldSpec("link", "a", "href"),
            FieldSpec("image", "img", "src"),
            FieldSpec("price_color", "p.price_color", ""),
        )
        (records,) = SelectorExtractor(part.item_selector, part.fields).extract(
            PAGES.page("pick/books.html")
        )
        assert len(records.rows) == BOOK_COUNT
        assert records.rows[0][2:] == (
            "A Light in the Attic",
            PAGES.url("pick/book-1.html"),
            PAGES.url("images/item.svg"),
            "£51.77",
        )
