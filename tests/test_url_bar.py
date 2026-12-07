from typing import Final

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from scrapelab.core.limits import MAX_URL_LENGTH
from scrapelab.core.models import RobotsVerdict
from scrapelab.ui.panels.url_bar import UrlBar

ADDRESS: Final[str] = "https://example.com/private/report"
ROBOTS_URL: Final[str] = "https://example.com/robots.txt"
RULE: Final[str] = "User-agent: *\nDisallow: /private/"
ALLOWED: Final[RobotsVerdict] = RobotsVerdict("https://example.com/", True, ROBOTS_URL, "")
BLOCKED: Final[RobotsVerdict] = RobotsVerdict(ADDRESS, False, ROBOTS_URL, RULE)


@pytest.fixture
def url_bar(qtbot: QtBot) -> UrlBar:
    """Hand a test an address bar that is closed after the test.

    Args:
        qtbot: pytest-qt's helper, which owns the widget.

    Returns:
        A new, empty address bar.
    """
    bar = UrlBar()
    qtbot.addWidget(bar)
    return bar


class TestUrlBarAddress:
    """Checks the address field and when analysis is requested."""

    def test_url_is_trimmed(self, url_bar: UrlBar) -> None:
        """Spaces typed around the address are not part of it."""
        QTest.keyClicks(self._field(url_bar), f"  {ADDRESS}  ")
        assert url_bar.url() == ADDRESS

    def test_set_url_fills_the_field(self, url_bar: UrlBar) -> None:
        """An address set from code is what ``url()`` returns."""
        url_bar.set_url(ADDRESS)
        assert url_bar.url() == ADDRESS
        assert self._field(url_bar).text() == ADDRESS

    def test_set_url_refuses_an_overlong_address(self, url_bar: UrlBar) -> None:
        """An address longer than ``MAX_URL_LENGTH`` is refused instead of cut."""
        with pytest.raises(ValueError, match="longer"):
            url_bar.set_url("https://example.com/" + "a" * MAX_URL_LENGTH)

    def test_enter_requests_analysis(self, url_bar: UrlBar, qtbot: QtBot) -> None:
        """Pressing Enter in the field announces the trimmed address."""
        field = self._field(url_bar)
        QTest.keyClicks(field, f" {ADDRESS} ")
        with qtbot.waitSignal(url_bar.analyse_requested) as blocker:
            QTest.keyClick(field, Qt.Key.Key_Return)
        assert blocker.args == [ADDRESS]

    def test_button_requests_analysis(self, url_bar: UrlBar, qtbot: QtBot) -> None:
        """Clicking Analyse announces the address."""
        url_bar.set_url(ADDRESS)
        button = url_bar.findChild(QPushButton, "analyseButton")
        assert button is not None
        with qtbot.waitSignal(url_bar.analyse_requested) as blocker:
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        assert blocker.args == [ADDRESS]

    def test_blank_address_requests_nothing(self, url_bar: UrlBar, qtbot: QtBot) -> None:
        """Enter or Analyse with a blank field emits no signal."""
        field = self._field(url_bar)
        button = url_bar.findChild(QPushButton, "analyseButton")
        assert button is not None
        QTest.keyClicks(field, "   ")
        with qtbot.assertNotEmitted(url_bar.analyse_requested):
            QTest.keyClick(field, Qt.Key.Key_Return)
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)

    @staticmethod
    def _field(url_bar: UrlBar) -> QLineEdit:
        """The bar's address field."""
        field = url_bar.findChild(QLineEdit, "urlField")
        assert field is not None
        return field


class TestUrlBarChip:
    """Checks the wording, tone and visibility of the robots.txt chip."""

    def test_chip_is_hidden_before_a_verdict(self, url_bar: UrlBar) -> None:
        """No chip is shown until robots.txt has answered."""
        assert not self._chip(url_bar).isVisibleTo(url_bar)

    def test_allowed_verdict_shows_a_green_chip(self, url_bar: UrlBar) -> None:
        """An allowed address gets the "allows" wording in the ``ok`` tone."""
        url_bar.show_verdict(ALLOWED)
        chip = self._chip(url_bar)
        assert chip.isVisibleTo(url_bar)
        assert "robots.txt allows this page" in chip.text()
        assert chip.property("tone") == "ok"
        assert ROBOTS_URL in chip.toolTip()

    def test_blocked_verdict_shows_a_red_chip_with_the_rule(self, url_bar: UrlBar) -> None:
        """A blocked address gets the "blocks" wording, the ``bad`` tone and the rule."""
        url_bar.show_verdict(BLOCKED)
        chip = self._chip(url_bar)
        assert "robots.txt blocks this page" in chip.text()
        assert chip.property("tone") == "bad"
        assert RULE in chip.toolTip()

    def test_new_verdict_replaces_the_old_one(self, url_bar: UrlBar) -> None:
        """The chip always shows the latest verdict."""
        url_bar.show_verdict(BLOCKED)
        url_bar.show_verdict(ALLOWED)
        chip = self._chip(url_bar)
        assert "allows" in chip.text()
        assert chip.property("tone") == "ok"

    def test_clear_verdict_hides_the_chip(self, url_bar: UrlBar) -> None:
        """After clearing, no verdict is shown."""
        url_bar.show_verdict(BLOCKED)
        url_bar.clear_verdict()
        chip = self._chip(url_bar)
        assert not chip.isVisibleTo(url_bar)
        assert chip.toolTip() == ""

    @staticmethod
    def _chip(url_bar: UrlBar) -> QLabel:
        """The bar's robots.txt chip."""
        chip = url_bar.findChild(QLabel, "robotsChip")
        assert chip is not None
        return chip
