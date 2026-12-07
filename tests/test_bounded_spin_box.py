from typing import Final

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from scrapelab.ui.panels.bounded_spin_box import BoundedSpinBox

MINIMUM: Final[int] = 1
MAXIMUM: Final[int] = 50
START: Final[int] = 5


@pytest.fixture
def spin(qtbot: QtBot) -> BoundedSpinBox:
    """Hand a test a shown spin box from 1 to 50 holding 5, with the focus.

    Args:
        qtbot: pytest-qt's helper, which owns the widget.

    Returns:
        The spin box.
    """
    widget = BoundedSpinBox()
    qtbot.addWidget(widget)
    widget.setRange(MINIMUM, MAXIMUM)
    widget.setValue(START)
    widget.show()
    qtbot.waitExposed(widget)
    widget.setFocus()
    return widget


class TestBoundedSpinBox:
    """Checks what typed whole numbers become when editing ends."""

    @pytest.mark.parametrize(
        ("typed", "expected"), [("51", MAXIMUM), ("999", MAXIMUM), ("0", MINIMUM), ("17", 17)]
    )
    def test_typed_number_becomes_the_nearest_allowed(
        self, spin: BoundedSpinBox, typed: str, expected: int
    ) -> None:
        """A number past a limit becomes that limit; one inside the range is kept."""
        spin.selectAll()
        QTest.keyClicks(spin, typed)
        QTest.keyClick(spin, Qt.Key.Key_Return)
        assert spin.value() == expected

    def test_letters_cannot_be_typed(self, spin: BoundedSpinBox) -> None:
        """Text that is no number is refused as Qt does, and the value stays."""
        spin.selectAll()
        QTest.keyClicks(spin, "abc")
        QTest.keyClick(spin, Qt.Key.Key_Return)
        assert spin.value() == START

    def test_correction_mode_is_to_the_nearest_value(self, spin: BoundedSpinBox) -> None:
        """The spin box is set to correct to the nearest value, not the previous one."""
        assert spin.correctionMode() is BoundedSpinBox.CorrectionMode.CorrectToNearestValue
