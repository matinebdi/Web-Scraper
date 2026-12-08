from collections.abc import Iterator
from typing import Final

import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor, QFont, QImage, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QStyle,
    QStyleOptionButton,
    QStyleOptionSpinBox,
    QWidget,
)
from pytestqt.qtbot import QtBot

from scrapelab.ui.app.theme import Theme
from scrapelab.ui.app.theme_manager import COLOURS, ThemeManager

CHIP_WIDTH: Final[int] = 120
CHIP_HEIGHT: Final[int] = 36
FIELD_WIDTH: Final[int] = 160
FIELD_HEIGHT: Final[int] = 36
# A pixel this far inside a spin button misses its border and its arrow.
BUTTON_INSET: Final[QPoint] = QPoint(4, 3)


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

    @pytest.mark.parametrize("theme", list(Theme))
    def test_disabled_check_box_square_is_filled(
        self, theme_manager: ThemeManager, qtbot: QtBot, theme: Theme
    ) -> None:
        """A disabled check box keeps a visible square, filled with ``disabled_field``."""
        theme_manager.apply(theme)
        box = QCheckBox("Tables")
        qtbot.addWidget(box)
        box.setEnabled(False)
        box.adjustSize()
        option = QStyleOptionButton()
        box.initStyleOption(option)
        square = box.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, box)
        image = box.grab().toImage()
        centre = image.pixelColor(square.center()).name().upper()
        assert centre == COLOURS[theme]["disabled_field"]
        disabled_base = box.palette().color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base)
        assert disabled_base == QColor(COLOURS[theme]["disabled_field"])

    @pytest.mark.parametrize("theme", list(Theme))
    def test_unticked_box_has_a_clear_border(
        self, theme_manager: ThemeManager, qtbot: QtBot, theme: Theme
    ) -> None:
        """An unticked box is a ``field`` square with a ``muted`` border, seen on any screen."""
        theme_manager.apply(theme)
        image, square = self._box_picture(qtbot, checked=False, enabled=True)
        colours = COLOURS[theme]
        assert self._pixel(image, square.left(), square.center().y()) == colours["muted"]
        assert self._pixel(image, square.left() + 1, square.center().y()) == colours["muted"]
        assert self._pixel(image, square.center().x(), square.center().y()) == colours["field"]

    @pytest.mark.parametrize("theme", list(Theme))
    def test_ticked_box_is_filled_with_the_accent_and_a_tick(
        self, theme_manager: ThemeManager, qtbot: QtBot, theme: Theme
    ) -> None:
        """A ticked box is filled with ``accent`` and holds a tick drawn in ``on_accent``."""
        theme_manager.apply(theme)
        image, square = self._box_picture(qtbot, checked=True, enabled=True)
        colours = COLOURS[theme]
        assert self._pixel(image, square.left(), square.center().y()) == colours["accent"]
        assert self._pixel(image, square.left() + 3, square.top() + 3) == colours["accent"]
        assert colours["on_accent"] in self._colours_inside(image, square)

    @pytest.mark.parametrize("theme", list(Theme))
    def test_disabled_boxes_stay_readable(
        self, theme_manager: ThemeManager, qtbot: QtBot, theme: Theme
    ) -> None:
        """Disabled: an ``indicator_disabled`` border, or fill with a ``surface`` tick when ticked."""
        theme_manager.apply(theme)
        colours = COLOURS[theme]
        image, square = self._box_picture(qtbot, checked=False, enabled=False)
        assert self._pixel(image, square.left(), square.center().y()) == colours["indicator_disabled"]
        image, square = self._box_picture(qtbot, checked=True, enabled=False)
        assert self._pixel(image, square.left() + 3, square.top() + 3) == colours["indicator_disabled"]
        assert colours["surface"] in self._colours_inside(image, square)

    @pytest.mark.parametrize("theme", list(Theme))
    def test_disabled_inputs_and_buttons_are_greyed(
        self, theme_manager: ThemeManager, qtbot: QtBot, theme: Theme
    ) -> None:
        """Disabled fields and buttons are filled with ``disabled_field`` in both themes."""
        theme_manager.apply(theme)
        for widget in (QLineEdit(), QPushButton()):
            qtbot.addWidget(widget)
            widget.setEnabled(False)
            widget.resize(FIELD_WIDTH, FIELD_HEIGHT)
            assert self._centre_colour(widget) == COLOURS[theme]["disabled_field"]

    @pytest.mark.parametrize("theme", list(Theme))
    def test_disabled_spin_box_keeps_its_arrow_buttons(
        self, theme_manager: ThemeManager, qtbot: QtBot, qapp: QApplication, theme: Theme
    ) -> None:
        """A disabled spin box's buttons stay, tinted ``spin_button_disabled``, arrows drawn."""
        theme_manager.apply(theme)
        spin = QSpinBox()
        qtbot.addWidget(spin)
        spin.setEnabled(False)
        spin.resize(FIELD_WIDTH, FIELD_HEIGHT)
        option = QStyleOptionSpinBox()
        spin.initStyleOption(option)
        up = spin.style().subControlRect(
            QStyle.ComplexControl.CC_SpinBox, option, QStyle.SubControl.SC_SpinBoxUp, spin
        )
        image = spin.grab().toImage()
        corner = image.pixelColor(up.topLeft() + BUTTON_INSET).name().upper()
        assert corner == COLOURS[theme]["spin_button_disabled"]
        colours = {image.pixelColor(x, up.center().y()).name() for x in range(up.left(), up.right())}
        assert len(colours) > 2, "the up arrow is drawn on the button"
        assert "image: none" not in qapp.styleSheet()

    @staticmethod
    def _box_picture(qtbot: QtBot, checked: bool, enabled: bool) -> tuple[QImage, QRect]:
        """A check box's picture at scale 1 and the place of its square in it."""
        box = QCheckBox("Images")
        qtbot.addWidget(box)
        box.setChecked(checked)
        box.setEnabled(enabled)
        box.adjustSize()
        option = QStyleOptionButton()
        box.initStyleOption(option)
        square = box.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, box)
        image = box.grab().toImage()
        assert image.devicePixelRatio() == 1, "the picture is taken at scale 1"
        return image, square

    @staticmethod
    def _pixel(image: QImage, x: int, y: int) -> str:
        """Colour of one pixel, as ``#RRGGBB``."""
        return image.pixelColor(x, y).name().upper()

    @staticmethod
    def _colours_inside(image: QImage, square: QRect) -> set[str]:
        """Every colour inside a square, as ``#RRGGBB``."""
        return {
            image.pixelColor(x, y).name().upper()
            for x in range(square.left(), square.right() + 1)
            for y in range(square.top(), square.bottom() + 1)
        }

    @staticmethod
    def _centre_colour(widget: QWidget) -> str:
        """Colour of the pixel in the middle of a widget's picture, as ``#RRGGBB``."""
        image = widget.grab().toImage()
        return image.pixelColor(image.width() // 2, image.height() // 2).name().upper()
