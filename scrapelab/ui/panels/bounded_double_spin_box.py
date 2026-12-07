from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QAbstractSpinBox, QDoubleSpinBox, QWidget


class BoundedDoubleSpinBox(QDoubleSpinBox):
    """A decimal spin box that turns a typed number beyond its limits into the limit.

    A plain ``QDoubleSpinBox`` refuses the keystroke that takes a number past its
    maximum, so typing 45 where 30 is the most leaves 4. This one accepts the number
    while it is typed and, when editing ends (Enter, or the focus leaves), replaces it
    with the nearest allowed number: 45 becomes 30, 0 becomes the minimum. Numbers are
    read in the spin box's locale, so a decimal comma works where the locale uses one.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        """Create a spin box that corrects to the nearest allowed value.

        Args:
            parent: Qt parent widget, or ``None``.
        """
        super().__init__(parent)
        self.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)

    def validate(
        self, text: str, pos: int
    ) -> tuple[QValidator.State, str, int]:
        """Let a number beyond the limits be typed; it is corrected when editing ends.

        Args:
            text: The text in the spin box.
            pos: The cursor position in it.

        Returns:
            Qt's verdict, the text and the cursor position; a number out of range is
            ``Intermediate`` instead of ``Invalid``.
        """
        state, checked, cursor = super().validate(text, pos)
        _, is_number = self.locale().toDouble(checked.strip())
        if state is QValidator.State.Invalid and is_number:
            return QValidator.State.Intermediate, checked, cursor
        return state, checked, cursor

    def fixup(self, text: str) -> str:
        """Replace a number beyond the limits with the nearest limit.

        Args:
            text: The text in the spin box when editing ended.

        Returns:
            The corrected text; text that is not a number is left to Qt.
        """
        number, ok = self.locale().toDouble(text.strip())
        if not ok:
            return super().fixup(text)
        return self.textFromValue(min(max(number, self.minimum()), self.maximum()))
