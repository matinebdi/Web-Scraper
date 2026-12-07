from typing import Final

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from scrapelab.ui.panels.bounded_double_spin_box import BoundedDoubleSpinBox

MINIMUM: Final[float] = 0.5
MAXIMUM: Final[float] = 30.0
START: Final[float] = 2.0
DECIMALS: Final[int] = 1


@pytest.fixture
def spin(qtbot: QtBot) -> BoundedDoubleSpinBox:
    """Hand a test a shown spin box from 0.5 to 30 holding 2.0, with the focus.

    Args:
        qtbot: pytest-qt's helper, which owns the widget.

    Returns:
        The spin box.
    """
    widget = BoundedDoubleSpinBox()
    qtbot.addWidget(widget)
    widget.setDecimals(DECIMALS)
    widget.setRange(MINIMUM, MAXIMUM)
    widget.setValue(START)
    widget.show()
    qtbot.waitExposed(widget)
    widget.setFocus()
    return widget


class TestBoundedDoubleSpinBox:
    """Checks what typed numbers become when editing ends."""

    @pytest.mark.parametrize(("typed", "expected"), [("45", MAXIMUM), ("0", MINIMUM), ("7", 7.0)])
    def test_typed_number_becomes_the_nearest_allowed(
        self, spin: BoundedDoubleSpinBox, typed: str, expected: float
    ) -> None:
        """A number past a limit becomes that limit; one inside the range is kept."""
        spin.selectAll()
        QTest.keyClicks(spin, typed)
        QTest.keyClick(spin, Qt.Key.Key_Return)
        assert spin.value() == expected

    def test_letters_cannot_be_typed(self, spin: BoundedDoubleSpinBox) -> None:
        """Text that is no number is refused as Qt does, and the value stays."""
        spin.selectAll()
        QTest.keyClicks(spin, "abc")
        QTest.keyClick(spin, Qt.Key.Key_Return)
        assert spin.value() == START

    def test_correction_mode_is_to_the_nearest_value(self, spin: BoundedDoubleSpinBox) -> None:
        """The spin box is set to correct to the nearest value, not the previous one."""
        assert spin.correctionMode() is BoundedDoubleSpinBox.CorrectionMode.CorrectToNearestValue
