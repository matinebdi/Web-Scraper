from typing import Final

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from scrapelab.core.limits import MAX_URL_LENGTH
from scrapelab.core.models import RobotsVerdict
from scrapelab.ui.panels.url_bar import NO_ADDRESS_MESSAGE, UrlBar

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

    def test_blank_address_is_still_announced(self, url_bar: UrlBar, qtbot: QtBot) -> None:
        """Analyse with a blank field announces an empty address, so the user can be told."""
        QTest.keyClicks(self._field(url_bar), "   ")
        with qtbot.waitSignal(url_bar.analyse_requested) as blocker:
            QTest.mouseClick(self._button(url_bar), Qt.MouseButton.LeftButton)
        assert blocker.args == [""]

    def test_running_disables_analyse_and_enter(self, url_bar: UrlBar, qtbot: QtBot) -> None:
        """While a run goes on, Analyse is disabled and Enter announces nothing."""
        field = self._field(url_bar)
        url_bar.set_url(ADDRESS)
        url_bar.set_running(True)
        assert not self._button(url_bar).isEnabled()
        assert field.isEnabled()
        with qtbot.assertNotEmitted(url_bar.analyse_requested):
            QTest.keyClick(field, Qt.Key.Key_Return)
            QTest.mouseClick(self._button(url_bar), Qt.MouseButton.LeftButton)
        url_bar.set_running(False)
        assert self._button(url_bar).isEnabled()
        with qtbot.waitSignal(url_bar.analyse_requested) as blocker:
            QTest.keyClick(field, Qt.Key.Key_Return)
        assert blocker.args == [ADDRESS]

    def test_focus_address_selects_the_whole_address(self, url_bar: UrlBar, qtbot: QtBot) -> None:
        """Asking for another address puts the focus in the field with its text selected."""
        url_bar.show()
        qtbot.waitExposed(url_bar)
        url_bar.activateWindow()
        url_bar.set_url(ADDRESS)
        url_bar.focus_address()
        field = self._field(url_bar)
        qtbot.waitUntil(field.hasFocus)
        assert field.selectedText() == ADDRESS

    @staticmethod
    def _button(url_bar: UrlBar) -> QPushButton:
        """The bar's Analyse button."""
        button = url_bar.findChild(QPushButton, "analyseButton")
        assert button is not None
        return button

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


class TestUrlBarCompletion:
    """Checks how a typed address is completed or refused before a run."""

    @pytest.mark.parametrize(
        ("typed", "completed"),
        [
            ("example.com", "https://example.com"),
            ("  example.com/list?page=2  ", "https://example.com/list?page=2"),
            ("localhost:8000/page.html", "https://localhost:8000/page.html"),
            ("127.0.0.1:8080", "https://127.0.0.1:8080"),
            ("//example.com/a", "https://example.com/a"),
            ("http://example.com/", "http://example.com/"),
            ("HTTPS://Example.com/", "HTTPS://Example.com/"),
        ],
    )
    def test_address_without_a_scheme_gets_https(self, typed: str, completed: str) -> None:
        """An address naming no scheme gets ``https://``; http and https are kept."""
        assert UrlBar.completed(typed) == completed

    @pytest.mark.parametrize(
        ("typed", "scheme"),
        [
            ("ftp://example.com/file", "ftp"),
            ("file:///C:/Users/report.html", "file"),
            ("mailto:someone@example.com", "mailto"),
            ("javascript:alert(1)", "javascript"),
        ],
    )
    def test_other_schemes_are_refused_in_plain_words(self, typed: str, scheme: str) -> None:
        """Any other scheme is refused with a sentence naming it and what to type instead."""
        with pytest.raises(ValueError, match="http:// or https://") as caught:
            UrlBar.completed(typed)
        assert f"“{scheme}:”" in str(caught.value)

    def test_blank_address_is_refused(self) -> None:
        """A blank address gives the same sentence as Run does."""
        with pytest.raises(ValueError) as caught:
            UrlBar.completed("   ")
        assert str(caught.value) == NO_ADDRESS_MESSAGE

    def test_completed_address_must_still_fit(self) -> None:
        """An address that is too long once completed is refused instead of cut."""
        with pytest.raises(ValueError, match="longer"):
            UrlBar.completed("a" * MAX_URL_LENGTH)
