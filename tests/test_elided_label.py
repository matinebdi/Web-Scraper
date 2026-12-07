from typing import Final

import pytest
from PySide6.QtWidgets import QHBoxLayout, QWidget
from pytestqt.qtbot import QtBot

from scrapelab.ui.panels.elided_label import ElidedLabel

TEXT: Final[str] = "Stopped on request after 1 page with 4 rows."
ELLIPSIS: Final[str] = "…"
HOLDER_HEIGHT: Final[int] = 40


class LabelProbe:
    """Tells whether a label shows its whole text, for ``waitUntil``."""

    def __init__(self, label: ElidedLabel) -> None:
        """Watch one label.

        Args:
            label: The label to watch.
        """
        self._label = label

    def is_whole(self) -> bool:
        """Tell whether the label shows its whole text.

        Returns:
            True when the text shown is the whole text.
        """
        return self._label.text() == self._label.full_text

    def is_cut(self) -> bool:
        """Tell whether the label is shortened with an ellipsis.

        Returns:
            True when the text shown ends in "…".
        """
        return self._label.text().endswith(ELLIPSIS)


@pytest.fixture
def holder(qtbot: QtBot) -> QWidget:
    """Hand a test a shown widget with an elided label as its only child.

    Args:
        qtbot: pytest-qt's helper, which owns the widget.

    Returns:
        The widget, shown, whose layout holds one ``ElidedLabel``.
    """
    widget = QWidget()
    qtbot.addWidget(widget)
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(ElidedLabel(widget))
    widget.show()
    qtbot.waitExposed(widget)
    return widget


class TestElidedLabel:
    """Checks shortening, the tooltip and the sizes the label asks for."""

    def test_text_that_fits_is_shown_whole(self, holder: QWidget, qtbot: QtBot) -> None:
        """With room enough, the whole text shows and the tooltip repeats it."""
        label = self._label(holder)
        label.set_full_text(TEXT)
        holder.resize(label.sizeHint().width() * 2, HOLDER_HEIGHT)
        qtbot.waitUntil(LabelProbe(label).is_whole)
        assert label.toolTip() == TEXT

    def test_text_is_cut_to_the_width_and_whole_again(self, holder: QWidget, qtbot: QtBot) -> None:
        """A narrow label ends in "…" within its width; widening shows the whole text."""
        label = self._label(holder)
        label.set_full_text(TEXT)
        holder.resize(label.sizeHint().width() // 2, HOLDER_HEIGHT)
        probe = LabelProbe(label)
        qtbot.waitUntil(probe.is_cut)
        assert label.fontMetrics().horizontalAdvance(label.text()) <= label.width()
        assert label.toolTip() == TEXT
        holder.resize(label.sizeHint().width() * 2, HOLDER_HEIGHT)
        qtbot.waitUntil(probe.is_whole)

    def test_sizes_never_force_a_wider_window(self, holder: QWidget) -> None:
        """The label asks for its whole text but can shrink to nothing."""
        label = self._label(holder)
        label.set_full_text(TEXT * 50)
        assert label.minimumSizeHint().width() == 0
        assert label.sizeHint().width() >= label.fontMetrics().horizontalAdvance(TEXT * 50)
        assert holder.minimumSizeHint().width() == 0

    def test_line_breaks_become_spaces_and_empty_clears(self, holder: QWidget) -> None:
        """The label stays on one line; an empty text clears it and its tooltip."""
        label = self._label(holder)
        label.set_full_text("first line\nsecond line")
        assert label.full_text == "first line second line"
        label.set_full_text("")
        assert label.text() == ""
        assert label.toolTip() == ""

    @staticmethod
    def _label(holder: QWidget) -> ElidedLabel:
        """The holder's label."""
        label = holder.findChild(ElidedLabel)
        assert label is not None
        return label
