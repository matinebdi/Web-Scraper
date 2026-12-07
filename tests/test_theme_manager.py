from collections.abc import Iterator
from typing import Final

import pytest
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QLabel
from pytestqt.qtbot import QtBot

from scrapelab.ui.app.theme import Theme
from scrapelab.ui.app.theme_manager import COLOURS, ThemeManager

CHIP_WIDTH: Final[int] = 120
CHIP_HEIGHT: Final[int] = 36


@pytest.fixture
def theme_manager(qapp: QApplication) -> Iterator[ThemeManager]:
    """Hand a test a theme manager and restore the application's look afterwards.

    Args:
        qapp: The test session's application.

    Yields:
        A manager that has just applied the light theme.
    """
    style_name = qapp.style().name()
    palette = QPalette(qapp.palette())
    font = QFont(qapp.font())
    yield ThemeManager(qapp)
    qapp.setStyleSheet("")
    qapp.setPalette(palette)
    qapp.setFont(font)
    qapp.setStyle(style_name)


class TestThemeManager:
    """Checks how themes are applied to the whole application."""

    def test_light_theme_is_applied_by_default(
        self, theme_manager: ThemeManager, qapp: QApplication
    ) -> None:
        """A new manager applies the light palette at once."""
        window = qapp.palette().color(QPalette.ColorRole.Window)
        assert theme_manager.theme is Theme.LIGHT
        assert window == QColor(COLOURS[Theme.LIGHT]["window"])

    def test_apply_switches_palette_and_style_sheet(
        self, theme_manager: ThemeManager, qapp: QApplication
    ) -> None:
        """Applying the dark theme changes the palette and the style sheet's colours."""
        theme_manager.apply(Theme.DARK)
        dark = COLOURS[Theme.DARK]
        assert theme_manager.theme is Theme.DARK
        assert qapp.palette().color(QPalette.ColorRole.Window) == QColor(dark["window"])
        assert qapp.palette().color(QPalette.ColorRole.Text) == QColor(dark["text"])
        assert dark["accent"] in qapp.styleSheet()
        assert COLOURS[Theme.LIGHT]["accent"] not in qapp.styleSheet()

    def test_style_sheet_has_no_unfilled_placeholder(
        self, theme_manager: ThemeManager, qapp: QApplication
    ) -> None:
        """Every ``$name`` in the template is replaced by a colour or a font list."""
        for theme in Theme:
            theme_manager.apply(theme)
            assert "$" not in qapp.styleSheet()

    def test_toggle_alternates_and_returns_the_new_theme(
        self, theme_manager: ThemeManager
    ) -> None:
        """Each toggle switches to the other theme and reports it."""
        first = (theme_manager.toggle(), theme_manager.theme)
        second = (theme_manager.toggle(), theme_manager.theme)
        assert first == (Theme.DARK, Theme.DARK)
        assert second == (Theme.LIGHT, Theme.LIGHT)

    def test_start_theme_can_be_chosen(self, qapp: QApplication) -> None:
        """A manager created with the dark theme applies it at once."""
        style_name = qapp.style().name()
        palette = QPalette(qapp.palette())
        font = QFont(qapp.font())
        manager = ThemeManager(qapp, Theme.DARK)
        window = qapp.palette().color(QPalette.ColorRole.Window)
        qapp.setStyleSheet("")
        qapp.setPalette(palette)
        qapp.setFont(font)
        qapp.setStyle(style_name)
        assert manager.theme is Theme.DARK
        assert window == QColor(COLOURS[Theme.DARK]["window"])

    def test_colour_tables_match_and_hold_valid_colours(self) -> None:
        """Both themes define the same keys, each with a colour Qt understands."""
        light, dark = COLOURS[Theme.LIGHT], COLOURS[Theme.DARK]
        assert set(light) == set(dark)
        for table in (light, dark):
            assert all(QColor.isValidColorName(value) for value in table.values())

    def test_chip_tone_property_picks_its_colours(
        self, theme_manager: ThemeManager, qtbot: QtBot
    ) -> None:
        """A chip is drawn in the tone its ``tone`` property names, in the current theme."""
        chip = QLabel()
        qtbot.addWidget(chip)
        chip.setProperty("role", "chip")
        chip.setProperty("tone", "bad")
        chip.resize(CHIP_WIDTH, CHIP_HEIGHT)
        assert self._centre_colour(chip) == COLOURS[Theme.LIGHT]["bad_bg"]
        chip.setProperty("tone", "ok")
        chip.style().unpolish(chip)
        chip.style().polish(chip)
        assert self._centre_colour(chip) == COLOURS[Theme.LIGHT]["ok_bg"]
        theme_manager.apply(Theme.DARK)
        assert self._centre_colour(chip) == COLOURS[Theme.DARK]["ok_bg"]

    @staticmethod
    def _centre_colour(widget: QLabel) -> str:
        """Colour of the pixel in the middle of a widget's picture, as ``#RRGGBB``."""
        image = widget.grab().toImage()
        return image.pixelColor(image.width() // 2, image.height() // 2).name().upper()
