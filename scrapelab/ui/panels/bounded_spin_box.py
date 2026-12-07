from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QAbstractSpinBox, QSpinBox, QWidget


class BoundedSpinBox(QSpinBox):
    """A whole-number spin box that turns a typed number beyond its limits into the limit.

    A plain ``QSpinBox`` refuses the keystroke that takes a number past its maximum, so
    typing 51 where 50 is the most leaves 5. This one accepts the number while it is
    typed and, when editing ends (Enter, or the focus leaves), replaces it with the
    nearest allowed number: 51 becomes 50, 0 becomes the minimum.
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
        """Let a whole number beyond the limits be typed; it is corrected when editing ends.

        Args:
            text: The text in the spin box.
            pos: The cursor position in it.

        Returns:
            Qt's verdict, the text and the cursor position; a whole number out of range
            is ``Intermediate`` instead of ``Invalid``.
        """
        state, checked, cursor = super().validate(text, pos)
        _, is_number = self.locale().toInt(checked.strip())
        if state is QValidator.State.Invalid and is_number:
            return QValidator.State.Intermediate, checked, cursor
        return state, checked, cursor

    def fixup(self, text: str) -> str:
        """Replace a whole number beyond the limits with the nearest limit.

        Args:
            text: The text in the spin box when editing ended.

        Returns:
            The corrected text; text that is not a whole number is left to Qt.
        """
        number, ok = self.locale().toInt(text.strip())
        if not ok:
            return super().fixup(text)
        return self.textFromValue(min(max(number, self.minimum()), self.maximum()))
